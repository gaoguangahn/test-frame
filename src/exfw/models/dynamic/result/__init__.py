from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .processor import DynamicResultProcessor

__all__ = ["DynamicResultProcessor"]


def __getattr__(name: str):
    if name == "DynamicResultProcessor":
        from .processor import DynamicResultProcessor
        return DynamicResultProcessor
    raise AttributeError(name)
