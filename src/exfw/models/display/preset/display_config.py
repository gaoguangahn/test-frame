"""显示 XML 配置处理；设备层只负责文件传输和命令执行。"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
import math
from pathlib import Path
import shlex
from tempfile import TemporaryDirectory
from uuid import uuid4
import xml.etree.ElementTree as ET

from exfw.aw.device.errors import InvalidArgumentError, OperationError


class DisplayConfig:
    def __init__(self, device):
        self.device = device
        self._backups: dict[str, str] = {}

    def _shell(self, command: str) -> str:
        return self.device.connection.adb.shell_checked(command)

    @staticmethod
    def _path(path: str) -> str:
        if not isinstance(path, str) or not path.startswith("/") or "\x00" in path:
            raise InvalidArgumentError("display configuration path must be absolute")
        return path

    def _read_tree(self, remote_path: str) -> ET.ElementTree:
        self._path(remote_path)
        with TemporaryDirectory(prefix="exfw_display_") as directory:
            local = Path(directory) / "config.xml"
            self.device.pull_file(remote_path, str(local))
            try:
                parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
                return ET.parse(local, parser=parser)
            except ET.ParseError as error:
                raise OperationError(f"invalid XML configuration: {remote_path}") from error

    @staticmethod
    def _parameter(tree: ET.ElementTree, name: str) -> ET.Element:
        if not isinstance(name, str) or not name.strip():
            raise InvalidArgumentError("parameter name must be a nonempty string")
        nodes = [node for node in tree.iter() if isinstance(node.tag, str) and (
            node.tag.rsplit("}", 1)[-1] == name or (
                node.tag.rsplit("}", 1)[-1] == "param" and node.get("name") == name
            )
        )]
        if len(nodes) != 1:
            raise OperationError(f"expected exactly one XML parameter {name!r}, found {len(nodes)}")
        return nodes[0]

    def get_parameter(self, remote_path: str, name: str) -> str:
        return (self._parameter(self._read_tree(remote_path), name).text or "").strip()

    def find_lcd_config(self, *, directory: str = "/product_h/etc/xml/lcd",
                        prefix: str = "LABCConfig_160") -> str:
        """匹配唯一配置文件；多个候选时要求调用方指定，避免选错产品配置。"""
        self._path(directory)
        if not isinstance(prefix, str) or not prefix or "/" in prefix or "\x00" in prefix:
            raise InvalidArgumentError("prefix must be a filename prefix")
        names = self._shell(f"ls -1 {shlex.quote(directory)}").splitlines()
        candidates = [name for name in names if name.startswith(prefix) and name.endswith(".xml")]
        if len(candidates) != 1:
            raise OperationError(f"expected one LCD configuration, found {candidates}")
        return f"{directory.rstrip('/')}/{candidates[0]}"

    def update_parameters(self, remote_path: str, values: Mapping[str, str | int | float]) -> None:
        """修改已有参数并保存首次修改前的原文件，close()/restore() 恢复原内容。"""
        if not isinstance(values, Mapping) or not values:
            raise InvalidArgumentError("values must be a nonempty parameter mapping")
        tree = self._read_tree(remote_path)
        # 全部参数通过校验后才开始改变手机上的文件。
        for name, value in values.items():
            if (isinstance(value, bool) or not isinstance(value, (str, int, float))
                    or (isinstance(value, float) and not math.isfinite(value))):
                raise InvalidArgumentError("XML parameter values must be strings or finite numbers")
            self._parameter(tree, name).text = str(value)
        if remote_path not in self._backups:
            backup = f"/data/local/tmp/exfw_display_{uuid4().hex}.bak"
            self._shell(f"cp -p {shlex.quote(remote_path)} {shlex.quote(backup)}")
            self._backups[remote_path] = backup
        uploaded = f"/data/local/tmp/exfw_display_{uuid4().hex}.xml"
        try:
            with TemporaryDirectory(prefix="exfw_display_") as directory:
                local = Path(directory) / "config.xml"
                tree.write(local, encoding="utf-8", xml_declaration=True)
                self.device.push_file(str(local), uploaded)
            # 写入已有文件以保留其权限；失败时用备份恢复。
            self._shell(f"cat {shlex.quote(uploaded)} > {shlex.quote(remote_path)}")
            written = self._read_tree(remote_path)
            if any((self._parameter(written, name).text or "") != str(value)
                   for name, value in values.items()):
                raise OperationError("display configuration readback differs from requested values")
        except Exception:
            self.restore(remote_path)
            raise
        finally:
            self._shell(f"rm -f {shlex.quote(uploaded)}")

    def restore(self, remote_path: str | None = None) -> None:
        paths = [remote_path] if remote_path is not None else list(reversed(self._backups))
        errors = []
        for path in paths:
            backup = self._backups.get(path)
            if backup is None:
                continue
            try:
                self._shell(f"cp -p {shlex.quote(backup)} {shlex.quote(path)}")
                self._shell(f"rm -f {shlex.quote(backup)}")
                del self._backups[path]
            except Exception as error:
                errors.append(error)
        if errors:
            raise ExceptionGroup("display configuration restoration failed", errors)

    @contextmanager
    def temporary_parameters(self, remote_path: str, values: Mapping[str, str | int | float]):
        if remote_path in self._backups:
            raise OperationError("configuration already has an active modification")
        try:
            self.update_parameters(remote_path, values)
            yield self
        finally:
            self.restore(remote_path)

    def close(self) -> None:
        self.restore()
