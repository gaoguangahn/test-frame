from __future__ import annotations

import argparse
from pathlib import Path

from ..result.parsed_store import PARSED_FILENAME
from .report_generate import generate_performance_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成动态模型 Excel 报告")
    parser.add_argument(
        "--task-dir",
        required=True,
        help="批次目录按 task_result.json 读取，手工合并目录无清单时扫描一级设备会话子目录。",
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
        help="按 main 设备序列号筛选，可重复传入。默认包含所选范围内的全部设备会话。",
    )
    parser.add_argument(
        "--round",
        type=int,
        default=None,
        help="按轮次筛选。默认包含全部轮次。",
    )
    parser.add_argument("--source", choices=("server", "local"), default="local", help="报告数据来源，默认 local；server 查询已上传的结果。")

    parser.add_argument(
        "--parsed-filename", default=PARSED_FILENAME,
        help="各测试床的本地解析文件名，默认 parsed_results.json。指定其他文件时保留原有 bd_jank。",
    )
    args = parser.parse_args(argv)
    try:
        output_file = generate_performance_report(
            Path(args.task_dir), Path(args.output),
            serial=args.serial, round=args.round, source=args.source, parsed_filename=args.parsed_filename,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"性能报告已保存至 {output_file}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
