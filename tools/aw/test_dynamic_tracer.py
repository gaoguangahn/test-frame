"""动态模型采集开关和操作级 Trace 代理的离线约定。"""

from contextlib import nullcontext
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from exfw.models.dynamic.capture.trace import DynamicTraceCollector
from exfw.models.dynamic.config import DynamicModelConfig


def test_capture_switch_disables_analysis_but_preserves_explicit_upload():
    config = DynamicModelConfig.model_validate({
        "capture": {"enabled": False},
        "analysis": {"enabled": True},
        "upload": {"enabled": True},
    }).prepare()
    assert config.capture is None and config.analysis is None
    assert config.upload_url is not None
    capture_only = DynamicModelConfig.model_validate({"analysis": {"enabled": False}}).prepare()
    assert capture_only.capture is not None and capture_only.analysis is None


@pytest.mark.parametrize("value", [False, {"enabled": "false"}, {"enabled": 0}])
def test_capture_requires_boolean_enabled(value):
    with pytest.raises(ValidationError) as invalid:
        DynamicModelConfig.model_validate({"capture": value})
    assert invalid.value.errors()[0]["loc"] == (("capture", "enabled") if isinstance(value, dict) else ("capture",))


def test_disabled_trace_has_no_device_path_or_manual_capture():
    tracer = DynamicTraceCollector(collector=None, case_name="test_browse", round_no=2)
    assert tracer.build_trace_name("AppSwipe1") == "browse_loop2_AppSwipe1"
    assert tracer.start_trace("main", "AppSwipe1") is None
    assert tracer.stop_trace("main") is None
    with pytest.raises(ValueError, match="business error"):
        with tracer.collect("main", "AppSwipe1") as path:
            assert path is None
            raise ValueError("business error")


def test_enabled_trace_forwards_named_calls_and_options():
    collector = Mock()
    collector.collect.return_value = nullcontext("file.pftrace")
    tracer = DynamicTraceCollector(collector=collector, case_name="test_browse", round_no=2)
    with tracer.collect("main", "AppSwipe1", description="scroll", delete_on_error=False) as path:
        assert path == "file.pftrace"
    collector.collect.assert_called_once_with(
        serial="main", name="browse_loop2_AppSwipe1", description="scroll", delete_on_error=False,
    )
    assert tracer.start_trace("main", "AppExit1") is collector.start_trace.return_value
    collector.start_trace.assert_called_once_with(serial="main", name="browse_loop2_AppExit1", description="")
    assert tracer.stop_trace("main") is collector.stop_trace.return_value
    collector.stop_trace.assert_called_once_with("main")
