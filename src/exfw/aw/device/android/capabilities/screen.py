"""设备截图和录屏生命周期，清理异常不得覆盖主异常。"""
import math
import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Lock, Thread

import cv2
import numpy as np

from .base import AndroidCapability
from ...errors import InvalidArgumentError, OperationError


class _RecordingOutput:
    """持续排空进程输出；默认只保留有界尾部，按需写完整日志。"""

    def __init__(self, video_path: Path, log_path: Path | None):
        self.video_path = video_path
        self.log_path = log_path
        self.started = Event()
        self.completed = Event()
        self.error: Exception | None = None
        self._tail = bytearray()
        self._lock = Lock()
        self._log = log_path.open("wb") if log_path is not None else None
        self._reader: Thread | None = None

    def start(self, stream) -> None:
        self._reader = Thread(target=self._read, args=(stream,), daemon=True)
        self._reader.start()

    def _read(self, stream) -> None:
        try:
            for line in iter(stream.readline, b""):
                with self._lock:
                    self._tail.extend(line)
                    del self._tail[:-8192]
                if self._log is not None:
                    try:
                        self._log.write(line)
                        self._log.flush()
                    except OSError as error:
                        self.error = error
                        self._log.close()
                        self._log = None
                if b"Recording started" in line:
                    self.started.set()
                if b"Recording complete" in line:
                    self.completed.set()
        except Exception as error:
            self.error = error
        finally:
            stream.close()
            if self._log is not None:
                self._log.close()

    def tail(self) -> str:
        with self._lock:
            return bytes(self._tail).decode("utf-8", errors="replace")

    def finish(self) -> None:
        if self._reader is not None:
            self._reader.join(timeout=1)
        elif self._log is not None:
            self._log.close()


class ScreenCapability(AndroidCapability):
    __case_api__ = "self.device.screen"

    def __init__(self, connection):
        super().__init__(connection)
        self._recordings: dict[subprocess.Popen, _RecordingOutput] = {}

    @property
    def scrcpy_path(self) -> str:
        """录屏程序路径。

        返回当前驱动使用的 scrcpy 路径，用于排查录屏环境。
        """
        return str(
            Path(__file__).resolve().parents[1]
            / "resources/scrcpy-win64-v2.5/scrcpy.exe"
        )

    def close(self) -> None:
        """释放录屏资源。

        停止本实例管理的全部录屏；逐项记录清理异常，继续释放其他录屏。
        """
        for process in tuple(self._recordings):
            try:
                self.stop_snap(process)
            except Exception:
                self.logger.exception("释放录屏失败: %s", self.serial)

    def _recording_error(self, process: subprocess.Popen, message: str) -> OperationError:
        output = self._recordings.get(process)
        if output is None:
            return OperationError(message)
        if output.log_path is not None:
            message += f"; scrcpy log: {output.log_path}"
        if output.error is not None:
            message += f"; output capture failed: {output.error}"
        return OperationError(f"{message}\n{output.tail()}")

    @staticmethod
    def _interrupt(process: subprocess.Popen, timeout: float) -> None:
        if os.name == "nt":
            # 辅助进程附着到 scrcpy 的独立控制台，仅向该控制台发送 Ctrl+C。
            subprocess.run(
                [sys.executable, "-m", "console_ctrl", str(process.pid)],
                creationflags=subprocess.CREATE_NO_WINDOW,
                capture_output=True,
                timeout=timeout,
                check=True,
            )
        else:
            process.send_signal(signal.SIGINT)

    def get_screen_size(self) -> tuple[int, int]:
        """获取当前屏幕尺寸。

        返回当前方向下的 (宽, 高)，单位像素。
        """
        return self.connection.refresh_screen_size()

    def screenshot(self, scale_factor: float = 1.0, *, max_side: int | None = None) -> np.ndarray:
        """获取屏幕截图。

        返回 OpenCV BGR 数组，shape[:2] 顺序为高、宽。默认原图。
        max_side 必须为正整数，指定后优先按最长边等比缩小，不放大原图；未指定时可用 scale_factor 缩放。
        缩略图宽高为 w、h，设备宽高为 width、height 时，图中点 (x, y) 可用
        (round(x * width / w), round(y * height / h)) 还原；已还原过的识别结果无需再换算。
        """
        if max_side is not None and (type(max_side) is not int or max_side <= 0):
            raise InvalidArgumentError("max_side must be a positive integer")

        try:
            image = self.device.screenshot(format="opencv")
            if image is None:
                raise OperationError("设备返回空截图")

            if not isinstance(image, np.ndarray):
                image = np.asarray(image)

            if max_side is not None:
                height, width = image.shape[:2]
                longest = max(width, height)
                if longest > max_side:
                    ratio = max_side / longest
                    image = cv2.resize(
                        image,
                        dsize=(max(1, round(width * ratio)), max(1, round(height * ratio))),
                        interpolation=cv2.INTER_AREA,
                    )
            elif scale_factor != 1.0:
                image = cv2.resize(
                    image, dsize=(0, 0), fx=scale_factor, fy=scale_factor
                )

            return image
        except Exception as e:
            e.add_note("读取或缩放设备截图失败")
            raise

    def start_snap(
        self, video_path: str, bit_rate: str = "4M", max_size: int = 1080,
        *, save_log: bool = False,
    ) -> subprocess.Popen:
        """手动启动录屏。

        返回已确认启动的录屏进程，跨代码段录制时保存此进程并在 finally 中调用 stop_snap。

        video_path 为电脑端 .mp4 或 .mkv 路径，bit_rate 指定码率，max_size 限制最长边像素。
        save_log=True 在视频旁保存同名附加 .log 的日志。
        """
        process = None
        output = None
        try:
            if type(save_log) is not bool:
                raise InvalidArgumentError("save_log must be boolean")
            path = Path(video_path).resolve()
            if path.suffix.lower() not in (".mp4", ".mkv"):
                raise InvalidArgumentError("video_path must end with .mkv or .mp4")
            if any(recording.video_path == path for recording in self._recordings.values()):
                raise InvalidArgumentError("this video path is already being recorded")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink(missing_ok=True)
            log_path = path.with_suffix(path.suffix + ".log") if save_log else None

            cmd = [
                self.scrcpy_path,
                "--no-audio",
                "--no-window",
                "--no-control",
                "--serial",
                self.serial,
                "--record",
                str(path),
                "--force-adb-forward",
                "--video-bit-rate",
                bit_rate,
                "--max-size",
                str(max_size),
            ]

            if path.suffix.lower() == ".mkv":
                cmd += ["--record-format", "mkv"]
            options = {}
            if os.name == "nt":
                startup = subprocess.STARTUPINFO()
                startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startup.wShowWindow = subprocess.SW_HIDE
                # CREATE_NO_WINDOW 没有可接收 Ctrl+C 的控制台。
                options.update(startupinfo=startup, creationflags=subprocess.CREATE_NEW_CONSOLE)
            output = _RecordingOutput(path, log_path)
            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **options)
            self._recordings[process] = output
            output.start(process.stdout)
            deadline = time.monotonic() + 10
            while True:
                code = process.poll()
                if code is not None:
                    output.finish()
                    raise self._recording_error(process, f"scrcpy exited before recording started ({code})")
                if output.error is not None:
                    raise self._recording_error(process, "scrcpy output capture failed")
                if output.started.is_set():
                    return process
                if time.monotonic() >= deadline:
                    raise self._recording_error(process, "scrcpy did not confirm recording within 10 seconds")
                time.sleep(0.1)
        except Exception:
            if process is not None and process in self._recordings:
                try:
                    self.stop_snap(process)
                except Exception:
                    self.logger.exception("清理启动失败的录屏进程")
            elif output is not None:
                output.finish()
            raise

    def stop_snap(self, record_proc: subprocess.Popen, timeout: float = 5) -> None:
        """停止指定录屏。

        record_proc 传 start_snap 返回的本实例录屏进程，建议在 finally 中调用。
        timeout 为正常停止等待的正有限秒数；先发送 Ctrl+C 并等待封装，超时强制清理且报告失败。
        """
        if record_proc is None:
            return
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
            raise InvalidArgumentError("timeout must be a positive finite number")
        if record_proc not in self._recordings:
            if record_proc.poll() is None:
                raise InvalidArgumentError("recording process does not belong to this device instance")
            return
        output = self._recordings[record_proc]
        try:
            code = record_proc.poll()
            if code is None:
                deadline = time.monotonic() + timeout
                try:
                    self._interrupt(record_proc, timeout)
                    code = record_proc.wait(timeout=max(0.001, deadline - time.monotonic()))
                except Exception as error:
                    if record_proc.poll() is None:
                        record_proc.kill()
                        record_proc.wait(timeout=timeout)
                    output.finish()
                    raise self._recording_error(
                        record_proc, "scrcpy did not stop gracefully; video may be incomplete"
                    ) from error
            output.finish()
            if code != 0:
                raise self._recording_error(record_proc, f"scrcpy exited with code {code}")
            path = output.video_path
            if output.error is not None or not path.is_file() or path.stat().st_size == 0 or not output.completed.is_set():
                raise self._recording_error(record_proc, "scrcpy did not complete the recording")
        finally:
            if record_proc.poll() is not None:
                output.finish()
                self._recordings.pop(record_proc, None)

    @contextmanager
    def recording(
        self,
        video_path: str,
        bit_rate: str = "4M",
        max_size: int = 1080,
        timeout: float = 5,
        *, save_log: bool = False,
    ):
        """在代码块内录屏。

        用 with device.recording(str(path), save_log=True): 包围待录操作，进入时启动，
        退出时自动停止并等待封装；timeout 为停止等待秒数。
        启动失败或未确认正常结束时检查异常和日志。

        video_path 为电脑端 .mp4 或 .mkv 路径，bit_rate 指定码率，max_size 限制最长边像素。
        save_log=True 在视频旁保存同名附加 .log 的日志。
        """
        proc = self.start_snap(
            video_path=video_path, bit_rate=bit_rate, max_size=max_size, save_log=save_log
        )
        try:
            yield proc
        except BaseException:
            try:
                self.stop_snap(proc, timeout=timeout)
            except Exception:
                self.logger.exception("用例异常后停止录屏失败")
            raise
        else:
            self.stop_snap(proc, timeout=timeout)
