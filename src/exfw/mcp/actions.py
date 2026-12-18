"""从模型显式声明的方法生成调用清单。只绑定当前驱动，不运行 pytest 或解析 Python 代码。"""

from dataclasses import dataclass
from functools import cache
from importlib import import_module
from inspect import getdoc, signature, unwrap
import json
from pathlib import Path
from typing import Any, Callable, get_type_hints

from pydantic import BaseModel, ConfigDict, create_model

from exfw import models


@dataclass(frozen=True)
class Action:
    name: str
    script_method: str
    bind: Callable
    method: Callable
    params: type[BaseModel]

    def describe(self):
        return {
            "action": self.name,
            "script_method": self.script_method,
            "description": getdoc(self.method),
            "parameters": self.params.model_json_schema(),
        }

    def prepare(self, args):
        # 校验发生在设备动作之前。JSON 严格模式支持枚举和元组，不把字符串当布尔值。
        values = self.params.model_validate_json(json.dumps(args, allow_nan=False))
        kwargs = dict(values)

        def execute(driver):
            self.method(self.bind(driver), **kwargs)

        return execute


def _parameters(method):
    hints = get_type_hints(unwrap(method))
    fields = {}
    for name, param in signature(method).parameters.items():
        if name == "self":
            continue
        default = ... if param.default is param.empty else param.default
        fields[name] = (hints[name], default)
    return create_model(method.__name__, __config__=ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False), **fields)


@cache
def catalog() -> dict[str, Action]:
    """只从仓库模型目录发现 actions.py，工具入参不能指定导入路径或任意方法。"""
    actions = {}
    for path in sorted(Path(models.__file__).parent.glob("*/actions.py")):
        model = path.parent.name
        module = import_module(f"exfw.models.{model}.actions")
        for method in module.ACTIONS:
            name = f"{model}.{method.__name__}"
            actions[name] = Action(name, f"{module.SCRIPT_OBJECT}.{method.__name__}",
                                   module.bind, method, _parameters(method))
    return actions


def list_actions(model: str | None = None) -> dict[str, Any]:
    """查询可复用的模型操作及脚本写法，无需连接手机。model 省略时列出全部。"""
    return {"actions": [action.describe() for name, action in catalog().items()
                        if model is None or name.split(".")[0] == model]}
