"""调用参数签名离线检查：保留 Python 绑定规则，不执行被索引的源码。"""

import inspect
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from exfw.mcp.api_catalog import load_catalog


@pytest.fixture
def entries(tmp_path):
    source = tmp_path / "src/exfw/aw"
    source.mkdir(parents=True)
    (source / "probe.py").write_text('''
raise RuntimeError("source must not execute")

class Probe:
    __case_api__ = "probe"

    def mixed(self, first: unknown(), /, second=unknown(), *rest, required, optional={}, **extras):
        """All parameter kinds."""

    @classmethod
    def factory(cls=unknown(), /, value=[]):
        """Defaulted bound receiver."""

    @staticmethod
    def static(value, *, flag=None):
        """Keep the first regular argument."""

    async def asynchronous(self, value, *, enabled=False):
        """Async binding rules."""

    def empty(self):
        """No call arguments."""

    @property
    def status(self) -> str:
        """Property without a callable signature."""

    @cached_property
    def cached(self) -> str:
        """Cached property without a callable signature."""
''', encoding="utf-8")
    return load_catalog(tmp_path, [])[0]


def test_all_parameter_kinds_and_default_placeholders(entries):
    entry = entries["Probe.mixed"]
    signature = entry.call_signature
    assert isinstance(signature, inspect.Signature)
    parameters = list(signature.parameters.values())
    assert [parameter.name for parameter in parameters] == [
        "first", "second", "rest", "required", "optional", "extras",
    ]
    assert [parameter.kind for parameter in parameters] == [
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.VAR_POSITIONAL,
        inspect.Parameter.KEYWORD_ONLY,
        inspect.Parameter.KEYWORD_ONLY,
        inspect.Parameter.VAR_KEYWORD,
    ]
    assert parameters[0].default is inspect.Parameter.empty
    assert parameters[1].default is None
    assert parameters[3].default is inspect.Parameter.empty
    assert parameters[4].default is None
    assert signature.bind(1, 2, 3, required=4, extra=5).arguments == {
        "first": 1, "second": 2, "rest": (3,), "required": 4, "extras": {"extra": 5},
    }
    with pytest.raises(TypeError):
        signature.bind(1)
    with pytest.raises(TypeError):
        signature.bind(first=1, required=2)
    assert entry.signature == "mixed(first: unknown(), /, second=unknown(), *rest, required, optional={}, **extras)"


def test_defaulted_receiver_removal_keeps_default_alignment(entries):
    entry = entries["Probe.factory"]
    assert str(entry.call_signature) == "(value=None)"
    assert entry.call_signature.bind().arguments == {}
    assert entry.signature == "factory(value=[])"


def test_static_and_async_parameter_binding(entries):
    static = entries["Probe.static"].call_signature
    assert static.bind("target", flag=True).arguments == {"value": "target", "flag": True}
    with pytest.raises(TypeError):
        static.bind("target", True)
    asynchronous = entries["Probe.asynchronous"].call_signature
    assert asynchronous.bind("target").arguments == {"value": "target"}
    assert str(entries["Probe.empty"].call_signature) == "()"


@pytest.mark.parametrize("name", ["status", "cached"])
def test_properties_have_no_call_signature(entries, name):
    entry = entries[f"Probe.{name}"]
    assert entry.is_property
    assert entry.call_signature is None
    assert entry.signature == f"{name} -> str"


def test_entries_remain_hashable_with_mutable_source_defaults(entries):
    lookup = {entry: name for name, entry in entries.items()}
    assert len(lookup) == len(entries)
    assert lookup[entries["Probe.mixed"]] == "Probe.mixed"
    assert lookup[entries["Probe.factory"]] == "Probe.factory"
