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
        """读取 XML 参数。

        从设备绝对路径 remote_path 按名称 name 读取唯一参数文本并去除两端空白。
        支持 <ManualMode>...</ManualMode> 或 <param name="IntervalTime">...</param>。
        参数缺失或重复时抛 OperationError，name 须为非空字符串。
        """
        return (self._parameter(self._read_tree(remote_path), name).text or "").strip()

    def find_lcd_config(self, *, directory: str = "/product_h/etc/xml/lcd",
                        prefix: str = "LABCConfig_160") -> str:
        """找到设备端配置文件。

        按设备绝对目录 directory 和文件名前缀 prefix 查找唯一 .xml LCD 配置，
        返回设备路径。候选不唯一时抛 OperationError，调用方须明确目标文件路径。
        prefix 不得包含斜杠或 NUL。
        """
        self._path(directory)
        if not isinstance(prefix, str) or not prefix or "/" in prefix or "\x00" in prefix:
            raise InvalidArgumentError("prefix must be a filename prefix")
        names = self._shell(f"ls -1 {shlex.quote(directory)}").splitlines()
        candidates = [name for name in names if name.startswith(prefix) and name.endswith(".xml")]
        if len(candidates) != 1:
            raise OperationError(f"expected one LCD configuration, found {candidates}")
        return f"{directory.rstrip('/')}/{candidates[0]}"

    def update_parameters(self, remote_path: str, values: Mapping[str, str | int | float]) -> None:
        """修改配置参数。

        values 为已有参数名到字符串或有限数值的非空字典，不接受布尔值。
        修改前须有目标文件读写权限。首次修改前保存完整原文件，适合跨步骤生效的修改。
        remote_path 必须为设备绝对路径，写后读回校验；失败时尝试恢复。
        配置写入不代表算法已生效，需要按设备要求加载并核对显示日志或实测。
        """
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
        """还原原始配置。

        传 remote_path 还原单个文件，省略时还原全部已备份文件。没有备份的文件跳过。
        恢复失败汇总为 ExceptionGroup，成功后移除备份记录。
        """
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
        """在代码块内临时修改配置。

        进入 with 后写入 values，返回当前管理器，退出时恢复完整原文件，包括异常退出。
        同一路径已有未恢复修改时不能再次开启临时修改。参数、权限与生效约束同
        update_parameters；读回仅验证文件内容，算法生效仍需日志或实测确认。
        """
        if remote_path in self._backups:
            raise OperationError("configuration already has an active modification")
        try:
            self.update_parameters(remote_path, values)
            yield self
        finally:
            self.restore(remote_path)

    def close(self) -> None:
        """关闭配置管理器。

        恢复管理器持有的全部文件修改，显示模型在用例结束时自动调用。
        不负责恢复亮度等设备设置，也不保证算法自动重新加载文件。
        """
        self.restore()
