import json
import os


class LogContext:
    """日志上下文"""

    def __init__(self, file_path: str, device_brand: str = "Honor"):
        self.file_path = file_path
        self.device_brand = device_brand

        self.name = os.path.basename(file_path)
        self.stem = os.path.splitext(self.name)[0]
        self._json_data = None

    @property
    def json_data(self):
        """懒加载 JSON 数据"""

        if self._json_data is not None:
            return self._json_data

        # 读取和格式错误由指标分析器转换为失败结果，不能伪装成空记录。
        with open(self.file_path, "r", encoding="utf-8-sig") as f:
            self._json_data = json.load(f)

        return self._json_data

    def iter_lines(self, encoding="utf-8", errors="ignore"):
        """流式读取日志"""

        with open(self.file_path, "r", encoding=encoding, errors=errors) as f:
            yield from f
