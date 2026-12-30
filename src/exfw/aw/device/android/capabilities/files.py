"""设备文件传输与删除，失败上下文随原始异常上抛。"""
import shlex

from .base import AndroidCapability


class FilesCapability(AndroidCapability):
    """单设备文件传输和删除。"""

    __case_api__ = "self.device.files"

    def pull_file(self, phone_path: str, local_path: str):
        """从手机拉取文件。

        phone_path 为设备端源路径，local_path 为电脑端目标路径。传输异常附带源和目标路径。
        """
        try:
            self.connection.adb.pull(phone_path, local_path)
        except Exception as e:
            e.add_note(f"ADB pull 失败: {phone_path} -> {local_path}")
            raise

    def push_file(self, local_path: str, phone_path: str):
        """向手机推送文件。

        local_path 为电脑端源路径，phone_path 为设备端目标路径。传输异常附带源和目标路径。
        """
        try:
            self.connection.adb.push(local_path, phone_path)
        except Exception as e:
            e.add_note(f"ADB push 失败: {local_path} -> {phone_path}")
            raise

    def delete_files(self, file_paths: list[str]):
        """删除设备端文件。

        file_paths 为设备端文件路径列表，空列表不执行操作，不支持目录。仅清理本用例创建的文件。
        """
        if not file_paths:
            return

        try:
            quoted_paths = " ".join(shlex.quote(p) for p in file_paths)
            self.shell_cmd(f"rm -f {quoted_paths}")
        except Exception as e:
            e.add_note(f"ADB 删除文件失败: {file_paths}")
            raise
