from __future__ import annotations

import argparse
from pathlib import Path

from .report_generate import generate_performance_report


def main() -> int:
    parser = argparse.ArgumentParser(description="生成动态模型 Excel 报告")
    parser.add_argument(
        "--task-dir",
        required=True,
        help="dynamic runner 输出目录，目录下必须包含 task_result.json。",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Excel 报告输出路径。",
    )
    parser.add_argument(
        "--serial",
        action="append",
        default=None,
        help="按 main 设备序列号筛选，可重复传入。默认包含 runner 下全部设备。",
    )
    parser.add_argument(
        "--round",
        type=int,
        default=None,
        help="按轮次筛选。默认包含全部轮次。",
    )
    parser.add_argument("--source", choices=("server", "local"), default="server", help="报告数据来源，默认 server；local 使用本地解析结果。")

    args = parser.parse_args()

    output_file = generate_performance_report(
        Path(args.task_dir), Path(args.output),
        serial=args.serial,
        round=args.round,
        source=args.source,
    )
    print(f"性能报告已保存至 {output_file}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
