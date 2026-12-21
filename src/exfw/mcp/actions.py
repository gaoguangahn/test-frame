"""统一查询和调用显式开放的公共设备方法与模型场景方法。"""

from dataclasses import dataclass
from functools import cache
from importlib import import_module
from inspect import getdoc, signature, unwrap
import json
from pathlib import Path
from typing import Any, Callable, get_type_hints

from pydantic import create_model

from exfw import models
from .device_actions import ACTIONS as DEVICE_ACTIONS, ActionArgs, FocusedText


@dataclass(frozen=True)
class Action:
    name: str
    script_method: str
    bind: Callable
    method: Callable
    params: type[ActionArgs]
    description: str | None = None

    def describe(self):
        return {
            "action": self.name,
            "script_method": self.script_method,
            "description": self.description or getdoc(self.method),
            "parameters": self.params.model_json_schema(),
        }

    def prepare(self, args, snapshot):
        # 校验发生在设备动作之前。JSON 严格模式支持枚举和元组，不把字符串当布尔值。
        values = self.params.model_validate_json(json.dumps(args, allow_nan=False))
        kwargs, evidence = values.resolve(snapshot)

        def execute(driver):
            # 方法名来自注册表，绝不使用请求字符串在驱动上查找任意属性。
            getattr(self.bind(driver), self.method.__name__)(**kwargs)

        return execute, {} if isinstance(values, FocusedText) else kwargs, evidence


def _parameters(method):
    hints = get_type_hints(unwrap(method))
    fields = {}
    for name, param in signature(method).parameters.items():
        if name == "self":
            continue
        default = ... if param.default is param.empty else param.default
        fields[name] = (hints[name], default)
    return create_model(method.__name__, __base__=ActionArgs, **fields)


@cache
def catalog() -> dict[str, Action]:
    """公共方法直接复用会话驱动，模型声明按需绑定同一个驱动。"""
    actions = {}
    for method, params, description in DEVICE_ACTIONS:
        name = f"device.{method.__name__}"
        actions[name] = Action(name, f"self.device.{method.__name__}", lambda driver: driver,
                               method, params, description)
    for path in sorted(Path(models.__file__).parent.glob("*/actions.py")):
        model = path.parent.name
        module = import_module(f"exfw.models.{model}.actions")
        for method in module.ACTIONS:
            name = f"{model}.{method.__name__}"
            actions[name] = Action(name, f"{module.SCRIPT_OBJECT}.{method.__name__}",
                                   module.bind, method, _parameters(method))
    return actions


def list_actions(model: str | None = None) -> dict[str, Any]:
    """离线查询公共设备方法和指定模型方法，返回参数及脚本写法。省略 model 列出全部。"""
    return {"actions": [action.describe() for name, action in catalog().items()
                        if model is None or name.split(".")[0] in ("device", model)]}
