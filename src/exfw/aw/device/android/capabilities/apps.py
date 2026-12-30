from collections.abc import Mapping
import shlex

from ...errors import InvalidArgumentError, OperationError
from .base import AndroidCapability


class AppsCapability(AndroidCapability):
    """按包名或指定 Activity 启动应用，按显式包名停止应用。"""

    __case_api__ = "self.device.apps"

    def install(self, apk_path):
        """安装 APK。

        apk_path 指向电脑端安装包，返回底层 ADB 安装结果。
        """
        return self.connection.adb.device.install(apk_path)

    def list_packages(self) -> list[str]:
        """列出已安装应用。

        返回包名列表，不能直接当作桌面图标名称使用。
        """
        return self.device.app_list()

    def info(self, package_name: str):
        """查询应用信息。

        package_name 为包名，返回底层 ADB 应用元数据查询结果。
        """
        return self.connection.adb.device.app_info(package_name)

    def uninstall(self, package_name: str) -> None:
        """卸载应用。

        移除指定包，失败抛出 OperationError。仅在用例明确要求卸载时调用。
        """
        self._require_text(package_name, "package_name")
        if not self.device.app_uninstall(package_name):
            raise OperationError(f"cannot uninstall {package_name}")

    def start_pkg(self, package_name: str):
        """按包名启动。

        打开应用默认入口，例如 device.start_pkg("com.android.settings")。
        启动后若下一步依赖界面就绪，应按业务条件等待。
        """
        self._require_text(package_name, "package_name")
        self.device.app_start(package_name)

    def start_activity(self, package_name: str, activity: str):
        """打开指定 Activity。

        传包名和相对或完整 Activity 类名，例如 device.start_activity("com.android.settings", ".Settings")。
        启动后若下一步依赖界面就绪，应按业务条件等待。
        """
        self._require_text(package_name, "package_name")
        self._require_text(activity, "activity")
        return self.device.app_start(package_name, activity=activity)

    def start_intent(self, action: str, *, data: str | None = None,
                     extras: Mapping[str, str | int | bool] | None = None) -> str:
        """发送 Intent 打开页面。

        action 为非空 Intent action，可附加 data URI 和 extras 字符串、整数或布尔值映射。
        返回 am start 输出文本，启动错误抛出 OperationError；依赖界面就绪时另行等待。
        """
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
        """停止应用。

        按显式包名强制停止，保留安装和数据，不查询前台或判断桌面。
        """
        self._require_text(package_name, "package_name")
        self.device.app_stop(package_name)

    @staticmethod
    def _require_text(value: str, name: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise InvalidArgumentError(f"{name} must be a non-empty string")
