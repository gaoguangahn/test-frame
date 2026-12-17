"""能力对象只保存共用连接；不另建连接或保存过期句柄。"""

from ..connection import AndroidConnection


class AndroidCapability:
    def __init__(self, connection: AndroidConnection):
        self.connection = connection

    @property
    def device(self):
        return self.connection.device

    @property
    def serial(self):
        return self.connection.serial

    @property
    def width(self):
        return self.connection.refresh_screen_size()[0]

    @property
    def height(self):
        return self.connection.refresh_screen_size()[1]

    @property
    def logger(self):
        return self.connection.logger

    def shell_cmd(self, cmd: str, timeout: int = 10) -> str:
        return self.connection.adb.shell(cmd, timeout)

    def adb_cmd(self, cmd: str, timeout: int = 10) -> str:
        return self.connection.adb.command(cmd, timeout)

    def shell_checked(self, cmd: str, timeout: float = 10) -> str:
        return self.connection.adb.shell_checked(cmd, timeout)
