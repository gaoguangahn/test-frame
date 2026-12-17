import shlex

from .base import AndroidCapability


class FilesCapability(AndroidCapability):
    """单设备文件传输和删除。"""

    def pull_file(self, phone_path: str, local_path: str):
        try:
            self.connection.adb.pull(phone_path, local_path)
        except Exception as e:
            self.logger.error(
                f"ADB pull failed: {phone_path} -> {local_path}, error: {e}"
            )
            raise

    def push_file(self, local_path: str, phone_path: str):
        try:
            self.connection.adb.push(local_path, phone_path)
        except Exception as e:
            self.logger.error(
                f"ADB push failed: {local_path} -> {phone_path}, error: {e}"
            )
            raise

    def delete_files(self, file_paths: list[str]):
        """删除手机内文件, 只允许传入文件列表, 不支持目录"""
        if not file_paths:
            return

        try:
            quoted_paths = " ".join(shlex.quote(p) for p in file_paths)
            self.shell_cmd(f"rm -f {quoted_paths}")
        except Exception as e:
            self.logger.error(f"ADB delete files failed: {file_paths}, error: {e}")
            raise
