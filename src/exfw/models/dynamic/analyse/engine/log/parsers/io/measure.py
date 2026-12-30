"""按 fs、block、scsi 分层汇总 ProcIOMeasure 的前 11 个延迟区间。"""

from ...base.base_analyser import BaseLogAnalyse


class IOMeasureAnalyser(BaseLogAnalyse):
    IO_KEYS = {"fs": "Latency-fs", "block": "Latency-blk", "scsi": "Latency-scsi"}

    def analyse(self, **kwargs):
        # 只为实际读到的区间累加计数，以区分缺失和真实的 0 次 IO。
        layers = {name: {} for name in self.IO_KEYS}
        current = None
        read_error = None
        for raw_line in self.context.iter_lines():
            line = raw_line.strip()
            # 旧采集会把节点读取错误和可用计数写入同一个文件。
            if line.startswith("cat:"):
                read_error = line
                continue
            if "Latency" in line:
                current = next((name for name in layers if name in line), None)
                continue
            if current is None or "IO" not in line:
                continue
            for index, item in enumerate(line.partition(":")[2].split()[:11]):
                try:
                    read, write, other = map(int, item.split("/"))
                except ValueError:
                    continue
                counts = layers[current].setdefault(index, [0, 0, 0])
                counts[0] += read
                counts[1] += write
                counts[2] += other

        if not any(layers.values()):
            return self.fail(read_error) if read_error else self.success({})
        result = {}
        for name, bins in layers.items():
            result.update(self._summarize(self.IO_KEYS[name], bins))
        return self.success(result)

    @staticmethod
    def _summarize(prefix, bins):
        def total(column, start=0, stop=11):
            values = [counts[column] for i, counts in bins.items() if start <= i < stop]
            return sum(values) if values else None

        return {
            f"{prefix}.read_cnt": total(0),
            f"{prefix}.write_cnt": total(1),
            f"{prefix}.other_cnt": total(2),
            f"{prefix}.all_cnt": sum(map(sum, bins.values())) if bins else None,
            f"{prefix}.read(4~8ms)": total(0, 3, 4),
            f"{prefix}.write(4~8ms)": total(1, 3, 4),
            f"{prefix}.read(8~16ms)": total(0, 4, 5),
            f"{prefix}.write(8~16ms)": total(1, 4, 5),
            f"{prefix}.read(>16ms)": total(0, 5),
            f"{prefix}.write(>16ms)": total(1, 5),
        }
