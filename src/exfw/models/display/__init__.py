"""显示测试模型：通用执行上下文与显示专属能力。"""

__all__ = ["DisplayCase"]


def __getattr__(name: str):
    if name == "DisplayCase":
        from .base_case import DisplayCase
        return DisplayCase
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
