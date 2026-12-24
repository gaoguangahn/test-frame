# 截图与录屏

通过 `self.device` 获取当前画面或保存电脑端视频。传输设备文件见[文件操作](files.md)。

## 屏幕尺寸与截图

### `get_screen_size` · 获取当前屏幕尺寸

`self.device.get_screen_size() -> tuple[int, int]`  [AdbDriver.get_screen_size](../../../../src/exfw/aw/device/android/driver.py#L396)

返回当前方向下的 `(宽, 高)`，单位像素。

### `screenshot` · 获取屏幕截图

`self.device.screenshot(scale_factor: float=1.0, *, max_side: int | None=None) -> np.ndarray`  [AdbDriver.screenshot](../../../../src/exfw/aw/device/android/driver.py#L399)

返回 OpenCV BGR 数组，`shape[:2]` 顺序为高、宽。默认原图，指定正整数 `max_side` 后优先按最长边等比缩小，不放大原图。未指定时可用 `scale_factor` 缩放。

```python
image = self.device.screenshot(max_side=1280)
h, w = image.shape[:2]
width, height = self.device.get_screen_size()
```

已知缩略图中像素点 `(x, y)` 时，用 `(round(x * width / w), round(y * height / h))` 还原设备坐标。已还原过的识别结果无需再换算。

## 录屏

### `recording` · 在代码块内录屏

`self.device.recording(video_path: str, bit_rate: str='4M', max_size: int=1080, timeout: float=5, *, save_log: bool=False)`  [AdbDriver.recording](../../../../src/exfw/aw/device/android/driver.py#L411)

进入 `with` 时启动录制，退出时自动停止。

`video_path` 为电脑端路径，`bit_rate` 指定码率，`max_size` 限制最长边像素。退出上下文时自动停止并等待封装，`timeout` 是停止等待秒数。`save_log=True` 在视频旁保存同名附加 `.log` 的日志。启动失败或未确认正常结束时检查异常和日志。

```python
from exfw.aw.device import Direction

path = self.case_artifacts.case_dir / "screen.mp4"
with self.device.recording(str(path), save_log=True):
    self.device.slide(direction=Direction.UP)
```

### `start_snap` · 手动启动录屏

`self.device.start_snap(video_path: str, bit_rate: str='4M', max_size: int=1080, *, save_log: bool=False) -> subprocess.Popen`  [AdbDriver.start_snap](../../../../src/exfw/aw/device/android/driver.py#L402)

返回录屏进程，参数含义同 `recording`。跨代码段录制时保存 `proc = self.device.start_snap(str(path))`。

### `stop_snap` · 停止指定录屏

`self.device.stop_snap(record_proc: subprocess.Popen, timeout: float=5)`  [AdbDriver.stop_snap](../../../../src/exfw/aw/device/android/driver.py#L408)

在 `finally` 中调用 `self.device.stop_snap(proc)`，传启动时返回的进程。`timeout` 为正常停止等待秒数。

### `scrcpy_path` · 录屏程序路径

`self.device.screen.scrcpy_path -> str`  [ScreenCapability.scrcpy_path](../../../../src/exfw/aw/device/android/capabilities/screen.py#L79)

返回驱动使用的 scrcpy 路径，用于排查录屏环境。
