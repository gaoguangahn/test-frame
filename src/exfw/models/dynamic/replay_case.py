from __future__ import annotations

import pytest

from exfw.replay import ReplayCase


class DynamicReplayCase(ReplayCase):
    """
    动态模型回放用例基类。

    普通动态模型用例应继承 DynamicCase；只有需要接入 replay 恢复能力的用例
    才继承本类。
    """

    @pytest.fixture(autouse=True)
    def _replay_case_context(self, dynamic_case_capture, dynamic_main_device):
        self.replay_device = dynamic_main_device

        engine = self.create_replay_engine()
        self._activate_replay_engine(engine)

        try:
            yield
        finally:
            self._deactivate_replay_engine()

    def recovery_step(self, attempt: int):
        """执行回放恢复动作。

        仅 DynamicReplayCase 的恢复回调，attempt 为尝试序号。默认在 replay_device
        上按一次返回键；普通 DynamicCase 不提供此方法。返回失败时抛出 RuntimeError。
        """
        del attempt

        try:
            self.replay_device.back()
        except Exception as error:
            raise RuntimeError("无法按返回键") from error
