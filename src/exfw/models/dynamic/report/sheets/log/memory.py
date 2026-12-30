"""内存明细页。内存字段与解析器共用同一份清单。"""
import json
from pathlib import Path

from ..detail import add_detail_sheet


_MEMORY_CONFIG = Path(__file__).resolve().parents[3] / "analyse/engine/log/configs/memory_metric.json"
_MEMORY_SOURCES = ("/proc/meminfo", "/proc/vmstat", "/proc/pressure/memory", "/dev/memcg/memory.psi_health_info")


class LogMemorySheet:
    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, sheets_data):
        fields = json.loads(_MEMORY_CONFIG.read_text(encoding="utf-8"))["memory_metrics"]
        memory = {
            "10.内存数据": [
                "sn", "loop", "case", "stage",
                *({source: fields[source]} for source in _MEMORY_SOURCES),
            ]
        }
        add_detail_sheet(self.excel, memory, sheets_data.get("proc_data", []))

        logs = {
            "11.内存日志": [
                "sn", "loop",
                {"dumpsys meminfo": fields["dumpsys_memory"]},
                {"/data/log/jank/health/mem_procs_killed.log": ["am_kill"]},
                {"logcat日志": ["lmkd"]},
            ]
        }
        add_detail_sheet(self.excel, logs, sheets_data.get("memory_log_data", []))
