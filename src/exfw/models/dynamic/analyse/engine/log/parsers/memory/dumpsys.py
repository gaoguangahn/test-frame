"""
Dumpsys Memory 日志分析模块

功能：解析 dumpsys meminfo 输出，提取 Free RAM、DMA-BUF、GPU、Used RAM、ZRAM 等内存指标。
"""

import re

from ...base.base_analyser import BaseLogAnalyse


class DumpsysMemoryAnalyser(BaseLogAnalyse):
    """解析 dumpsys meminfo 输出，提取 Free RAM、DMA-BUF、GPU、Used RAM、ZRAM 等内存指标"""

    def analyse(self, **kwargs):
        file_data = {}
        try:
            tail_lines = []

            for line in self.context.iter_lines():
                tail_lines.append(line)

                if len(tail_lines) > 50:
                    tail_lines.pop(0)

            for raw_line in tail_lines:
                line = raw_line.strip()
                if not line:
                    continue

                # Free RAM
                if line.startswith("Free RAM:"):
                    value = line.split(":", 1)[1].strip()
                    file_data["dumpsys meminfo.FreeRAM"] = value or None

                # DMA-BUF
                elif line.startswith("DMA-BUF:"):
                    match = re.search(
                        r"\(\s*(-?[\d,]+)K\s*mapped\s*\+\s*(-?[\d,]+)K\s*unmapped\s*\)",
                        line,
                    )
                    if not match:
                        continue

                    file_data["dumpsys meminfo.DMA-BUF_mapped"] = (
                        match.group(1).replace(",", "") + "K"
                    )
                    file_data["dumpsys meminfo.DMA-BUF_unmapped"] = (
                        match.group(2).replace(",", "") + "K"
                    )

                # GPU
                elif line.startswith("GPU:"):
                    match = re.search(
                        r"\(\s*(-?[\d,]+)K\s*dmabuf\s*\+\s*(-?[\d,]+)K\s*private\s*\)",
                        line,
                    )

                    if not match:
                        continue

                    file_data["dumpsys meminfo.GPU_dmabuf"] = (
                        match.group(1).replace(",", "") + "K"
                    )
                    file_data["dumpsys meminfo.GPU_private"] = (
                        match.group(2).replace(",", "") + "K"
                    )

                # Used RAM
                elif line.startswith("Used RAM:"):
                    match = re.search(
                        r"\(\s*(-?[\d,]+)K\s*used pss\s*\+\s*(-?[\d,]+)K\s*kernel\s*\)",
                        line,
                    )
                    if not match:
                        continue

                    file_data["dumpsys meminfo.UsedRAM_usedpss"] = (
                        match.group(1).replace(",", "") + "K"
                    )
                    file_data["dumpsys meminfo.UsedRAM_kernel"] = (
                        match.group(2).replace(",", "") + "K"
                    )

                # ZRAM
                elif line.startswith("ZRAM:"):
                    match = re.search(
                        r"ZRAM:\s*([-\d,]+)K\s*physical used for\s*([-\d,]+)K\s*in swap\s*\(\s*([-\d,]+)K\s*total swap\s*\)",
                        line,
                    )
                    if not match:
                        continue

                    file_data["dumpsys meminfo.ZRAM_physical_used"] = (
                        match.group(1).replace(",", "") + "K"
                    )
                    file_data["dumpsys meminfo.ZRAM_swap"] = (
                        match.group(2).replace(",", "") + "K"
                    )
                    file_data["dumpsys meminfo.ZRAM_total_swap"] = (
                        match.group(3).replace(",", "") + "K"
                    )

            return self.success(file_data)

        except Exception as e:
            return self.fail(e)
