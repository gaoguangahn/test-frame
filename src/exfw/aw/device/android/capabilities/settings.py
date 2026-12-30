"""Android 设置读写，不包含页面路径或厂商特性流程。"""

import re
import shlex

from ...errors import InvalidArgumentError, OperationError
from .base import AndroidCapability


class SettingsCapability(AndroidCapability):
    __case_api__ = "self.device.settings"

    @staticmethod
    def _arguments(namespace: str, key: str, user: int | str) -> str:
        if namespace not in ("system", "secure", "global"):
            raise InvalidArgumentError("namespace must be system, secure or global")
        if not isinstance(key, str) or not re.fullmatch(r"[\w.-]+", key, re.ASCII):
            raise InvalidArgumentError("invalid settings key")
        if user != "current" and (type(user) is not int or user < 0):
            raise InvalidArgumentError("user must be current or a non-negative user ID")
        return f"--user {user} {{action}} {namespace} {key}"

    def get(self, namespace: str, key: str, *, user: int | str = "current") -> str | None:
        """读取原始设置值。

        返回字符串，设置不存在时返回 None。

        namespace 取 system、secure 或 global。user 默认 current 当前用户，
        也可传非负整数用户 ID。
        """
        arguments = self._arguments(namespace, key, user).format(action="get")
        value = self.shell_checked(f"settings {arguments}").strip()
        return None if value == "null" else value

    def get_int(self, namespace: str, key: str, *, user: int | str = "current") -> int:
        """读取整数设置值。

        返回整数，缺失或无法解析为整数时抛出 OperationError。
        例如 device.settings.get_int("system", "screen_off_timeout")。

        namespace 取 system、secure 或 global。user 默认 current 当前用户，
        也可传非负整数用户 ID。
        """
        value = self.get(namespace, key, user=user)
        try:
            return int(value)
        except (ValueError, TypeError) as error:
            raise OperationError(f"{namespace}.{key} is not an integer: {value!r}") from error

    def get_bool(self, namespace: str, key: str, *, user: int | str = "current") -> bool:
        """读取布尔设置值。

        将 0 或 1 解析为布尔值，缺失或无效时抛出 OperationError。

        namespace 取 system、secure 或 global。user 默认 current 当前用户，
        也可传非负整数用户 ID。
        """
        value = self.get_int(namespace, key, user=user)
        if value not in (0, 1):
            raise OperationError(f"{namespace}.{key} is not a boolean: {value}")
        return bool(value)

    def put(self, namespace: str, key: str, value: str | int | bool,
            *, user: int | str = "current") -> None:
        """写入系统设置。

        value 接受字符串、整数或布尔值，写入后读回确认。
        修改前保存原值，不能直接写回 None。

        namespace 取 system、secure 或 global。user 默认 current 当前用户，
        也可传非负整数用户 ID。
        """
        arguments = self._arguments(namespace, key, user).format(action="put")
        if type(value) not in (str, int, bool):
            raise InvalidArgumentError("settings value must be a string, integer or boolean")
        text = str(int(value)) if isinstance(value, bool) else str(value)
        self.shell_checked(f"settings {arguments} {shlex.quote(text)}")
        observed = self.get(namespace, key, user=user)
        if observed != text:
            raise OperationError(f"{namespace}.{key} did not change to {text!r}: {observed!r}")
