"""从同一份内存快照中独立提取 meminfo、vmstat、pressure 和 PSI 指标。"""

from pathlib import Path

from ...base.base_analyser import BaseLogAnalyse
from ....utils.util import load_from_json


class ProcMemoryAnalyser(BaseLogAnalyse):
    def __init__(self, context):
        super().__init__(context)
        path = Path(__file__).resolve().parents[2] / "configs" / "memory_metric.json"
        config = load_from_json(path)
        if not config:
            raise RuntimeError("读取配置文件 memory_metric.json 失败")
        self.metrics = config["memory_metrics"]

    def analyse(self, **kwargs):
        data = {}
        reclaim = []
        # 部分设备缺少某个数据源，按当前行识别指标，避免依赖上一段是否出现。
        for raw_line in self.context.iter_lines():
            line = raw_line.strip()
            if not line:
                continue
            if ":" in line:
                key, value = line.split(":", 1)
                self._parse_memory_field(key.strip(), value, data)
                continue

            key, *fields = line.split()
            if key in ("some", "full"):
                self._parse_pressure(key, fields, data)
            elif key in self.metrics["/proc/vmstat"] and key != "direct_reclaim":
                data[f"/proc/vmstat.{key}"] = fields[0] if fields and fields[0].isdecimal() else None
            elif key.startswith(("allocstall_dma", "allocstall_normal", "allocstall_movable")):
                if fields and fields[0].isdecimal():
                    reclaim.append(int(fields[0]))

        # 保留原有 direct_reclaim 的 allocstall 求和口径。
        if data or reclaim:
            data["/proc/vmstat.direct_reclaim"] = sum(reclaim) if reclaim else None
        return self.success(data)

    def _parse_memory_field(self, key, value, data):
        fields = value.split()
        token = fields[0] if fields else None
        if key in self.metrics["/proc/meminfo"]:
            try:
                data[f"/proc/meminfo.{key}"] = int(token) if token else None
            except ValueError:
                data[f"/proc/meminfo.{key}"] = None
        elif key in self.metrics["/dev/memcg/memory.psi_health_info"]:
            data[f"/dev/memcg/memory.psi_health_info.{key}"] = token

    def _parse_pressure(self, prefix, fields, data):
        for field in fields:
            name, _, value = field.partition("=")
            key = f"{prefix}_{name}"
            if key in self.metrics["/proc/pressure/memory"]:
                try:
                    data[f"/proc/pressure/memory.{key}"] = float(value)
                except ValueError:
                    data[f"/proc/pressure/memory.{key}"] = None
