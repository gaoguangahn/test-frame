"""连接 pytest 会话生命周期与通用 session 结果存储。"""
import pytest

from exfw.pytest_framework.result.store import SESSION_RESULT_KEY


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus) -> None:
    store = session.config.stash.get(SESSION_RESULT_KEY, None)
    if store is not None:
        store.finish(int(exitstatus))
