from dataclasses import dataclass, field
from typing import Any


@dataclass
class LLMConfig:
    base_url: str = "http://10.163.5.71:8081/v1/chat/completions"
    model: str = "qwen3.5-27b-q5_k_m.gguf"
    temperature: float | None = 0.2
    top_p: float | None = 0.9
    max_tokens: int = 1024
    timeout: int = 300
    headers: dict[str, str] = field(default_factory=dict, repr=False)
    extra_body: dict[str, Any] = field(default_factory=dict, repr=False)
