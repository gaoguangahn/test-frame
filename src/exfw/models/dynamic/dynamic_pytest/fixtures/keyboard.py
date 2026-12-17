"""按用例目录定位动态模型的键盘资源，调用时创建助手。"""

from collections.abc import Callable
from pathlib import Path

import pytest

from exfw.aw.device.android.driver import AdbDriver
from exfw.aw.keyboard import Keyboard
from ...device import DynamicDevice


_KEYBOARD_INSTANCES = pytest.StashKey[dict[tuple[Path, str], Keyboard]]()


@pytest.fixture(scope="module")
def dynamic_keyboard_resources_dir(request: pytest.FixtureRequest) -> Path:
    """默认取用例文件旁的 resources，测试套可以覆盖此 fixture。"""
    return request.path.parent / "resources"


@pytest.fixture(scope="module")
def keyboard_factory(
    request: pytest.FixtureRequest,
    dynamic_keyboard_resources_dir: Path,
) -> Callable[[AdbDriver | DynamicDevice], Keyboard]:
    """同一会话内，按资源目录和设备复用键盘助手。"""
    resources_dir = dynamic_keyboard_resources_dir.resolve()
    instances = request.config.stash.setdefault(_KEYBOARD_INSTANCES, {})

    def get_agent(driver: AdbDriver | DynamicDevice) -> Keyboard:
        key = (resources_dir, driver.serial)
        if key not in instances:
            agent = Keyboard(
                driver=driver,
                resources_dir=resources_dir,
            )

            model_name = getattr(driver, "model", "Unknown_Model")
            agent.init_by_model(model_name)

            instances[key] = agent

        # 坐标资源可以复用，动作必须绑定当前用例的动态设备与统计。
        agent = instances[key]
        agent.driver = driver
        agent.width, agent.height = driver.width, driver.height
        return agent

    return get_agent
