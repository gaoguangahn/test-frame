"""界面适配巡检专用的 pytest 命令行参数。"""

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.getgroup("ui_adaptation").addoption(
        "--ui-review", action="store_true", default=False,
        help="巡检过程中对截图去重并在后台逐张审核。",
    )
