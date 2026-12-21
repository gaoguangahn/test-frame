from collections.abc import Mapping
import shlex

from ...errors import InvalidArgumentError, OperationError
from .base import AndroidCapability


class AppsCapability(AndroidCapability):
    """按包名或指定 Activity 启动应用，按显式包名停止应用。"""

    def install(self, apk_path):
        """安装指定 APK。"""
        return self.connection.adb.device.install(apk_path)

    def list_packages(self) -> list[str]:
        """列出已安装包名，不推断桌面显示名称。"""
        return self.device.app_list()

    def info(self, package_name: str):
        """查询指定应用信息，保持 ADB 后端的返回类型。"""
        return self.connection.adb.device.app_info(package_name)

    def uninstall(self, package_name: str) -> None:
        """卸载指定应用；失败时抛出设备操作异常。"""
        self._require_text(package_name, "package_name")
        if not self.device.app_uninstall(package_name):
            raise OperationError(f"cannot uninstall {package_name}")

    def start_pkg(self, package_name: str):
        """通过包名启动应用"""
        self._require_text(package_name, "package_name")
        self.device.app_start(package_name)

    def start_activity(self, package_name: str, activity: str):
        """启动指定 Activity，支持相对类名或完整类名。"""
        self._require_text(package_name, "package_name")
        self._require_text(activity, "activity")
        return self.device.app_start(package_name, activity=activity)

    def start_intent(self, action: str, *, data: str | None = None,
                     extras: Mapping[str, str | int | bool] | None = None) -> str:
        """通过 Intent action 启动页面，可附加 URI 和字符串、整数、布尔参数。"""
        self._require_text(action, "action")
        args = ["am", "start", "-a", action]
        if data is not None:
            self._require_text(data, "data")
            args.extend(("-d", data))
        if extras is not None:
            if not isinstance(extras, Mapping):
                raise InvalidArgumentError("extras must be a mapping")
            for key, value in extras.items():
                self._require_text(key, "extra name")
                if isinstance(value, bool):
                    args.extend(("--ez", key, str(value).lower()))
                elif type(value) is int:
                    args.extend(("--ei", key, str(value)))
                elif isinstance(value, str):
                    args.extend(("--es", key, value))
                else:
                    raise InvalidArgumentError("intent extras must be strings, integers or booleans")
        output = self.shell_checked(shlex.join(args))
        if any(line.lstrip().startswith(("Error:", "Exception", "SecurityException"))
               for line in output.splitlines()):
            raise OperationError(f"cannot start intent: {output}")
        return output

    def stop_app(self, package_name: str):
        """停止指定包名的应用，不查询前台或判断桌面。"""
        self._require_text(package_name, "package_name")
        self.device.app_stop(package_name)

    @staticmethod
    def _require_text(value: str, name: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise InvalidArgumentError(f"{name} must be a non-empty string")
