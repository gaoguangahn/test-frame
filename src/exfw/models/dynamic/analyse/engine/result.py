"""Shared parser result; fields and serialization match the original engines."""
from dataclasses import asdict, dataclass


@dataclass
class AnalyseResult[T]:
    success: bool
    data: T | None = None
    error: str = ""

    def to_dict(self):
        return asdict(self)
