"""单设备会话，独立维护当前快照与动作回执。"""

import time
from collections.abc import Iterator
from typing import Any

from exfw.aw.device import AdbDriver
from .snapshot import Snapshot


class DeviceSession:
    def __init__(self, device: AdbDriver, revisions: Iterator[int]):
        self.device = device
        self.snapshot: Snapshot | None = None
        self._revisions = revisions

    def observe(self) -> dict[str, Any]:
        self.snapshot = None
        self.snapshot = Snapshot(self.device, next(self._revisions))
        return {"serial": self.device.serial, **self.snapshot.describe()}

    def execute(self, action, args, evidence=None, *, redact=False):
        # 动作名来自独立工具中的固定值，和工具调用参数无关。
        execute = getattr(self.device, action)
        # 参数无效时保留快照，动作一旦发出就不得再次使用旧编号。
        before = self.snapshot.screen if self.snapshot else None
        self.snapshot = None
        try:
            execute(**args)
        except Exception as error:
            raise RuntimeError(f"动作结果不确定，请先 observe 再判断是否重试。{error}") from error

        time.sleep(1)
        result = dict(serial=self.device.serial, action=action, args={} if redact else args,
                      before_activity=before.activity if before else None,
                      before_package=before.package if before else None)
        if evidence:
            result.update(evidence)
        try:
            after = self.observe()
        except Exception as error:
            return {**result, "observation_error": f"动作已发出，请 observe，勿直接重复动作。{error}"}
        return {**result, "after_activity": after["activity"], "after": after}
