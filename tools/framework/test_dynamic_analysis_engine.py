"""使用默认解析配置和临时文件离线回归单文件解析。"""
import json
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from exfw.models.dynamic.analyse import trace_analysis
from exfw.models.dynamic.analyse.engine import AnalyseResult, TraceParser
from exfw.models.dynamic.analyse.engine.trace.base import trace_processor_handler
from exfw.models.dynamic.analyse.log_analysis import parse_log_file
from exfw.models.dynamic.analyse.profile import load_analysis_profile
from exfw.models.dynamic.analyse.trace_analysis import parse_trace_file


def test_actionstats_preserves_zero_counts_and_time_without_matching_events(tmp_path):
    path = tmp_path / "actionstats_37.bd"
    event = {
        "strComment": "ANIMATION_JANK_FRAME",
        "Marks": [{"Mark": "16"}, {"Mark": "32"}],
        "Items": [{"name": "demo#OPEN", "Counts": [{"Count": "0"}, {"Count": "2"}]}],
    }
    path.write_text(json.dumps({"BigData": [event]}), encoding="utf-8-sig")
    metrics = load_analysis_profile().log["radar"]
    result = parse_log_file(path, metrics)

    assert (result["log_file"], result["log_name"], result["metrics"]) == (str(path), path.name, metrics)
    assert result["success"] is True and result["error"] is None
    assert result["data"] == {
        "parse_animation_jank": {"time": 37, "data": [{
            "Comment": "ANIMATION_JANK_FRAME", "Name": "demo", "Type": "OPEN",
            "Marks": [16, 32], "Counts": [0, 2],
        }]},
        "parse_fling_jank": {"time": 37, "data": []},
        "parse_fluency_fling_jank": {"time": 37, "data": []},
    }


@pytest.mark.parametrize("content", ['{"BigData":', '{"BigData": {}}'])
def test_invalid_actionstats_does_not_contribute_time(tmp_path, content):
    path = tmp_path / "actionstats_37.bd"
    path.write_text(content, encoding="utf-8")
    result = parse_log_file(path, load_analysis_profile().log["radar"])
    assert result["success"] is False and result["error"]
    assert not result["data"]


@pytest.mark.parametrize("scene", ["AppLaunch", "AppExit", "AppClick", "CameraPhoto"])
@patch.object(trace_processor_handler, "TraceProcessor")
def test_required_startup_sql_failure_is_not_an_empty_success(processor_cls, tmp_path, scene):
    path = tmp_path / f"case__{scene}.pftrace"
    path.touch()
    config, = load_analysis_profile().trace[scene]
    processor = processor_cls.return_value
    frames = [pd.DataFrame({"start_ts": [1], "end_ts": [2_000_000_001]})]
    if config["metric"] == "startup_transition":
        frames.append(pd.DataFrame({"upid": [7]}))
    processor.query.return_value.as_pandas_dataframe.side_effect = [*frames, RuntimeError("startup SQL")]

    result = parse_trace_file(path, config)

    assert (result["trace_file"], result["trace_name"]) == (str(path), path.name)
    assert result["metric"] == config["metric"]
    assert result["trace_info"] == {"trace_length": 2.0, "trace_start": 1, "trace_end": 2_000_000_001}
    assert result["success"] is False and "startup SQL" in result["error"]
    processor.close.assert_called_once_with()


@patch.object(trace_processor_handler, "TraceProcessor")
def test_perfetto_lifetime_matches_trace_parser_context(processor_cls, tmp_path):
    path = tmp_path / "sample.pftrace"
    path.touch()
    parser = TraceParser(str(path))
    processor_cls.assert_not_called()
    processor = processor_cls.return_value
    processor.query.return_value.as_pandas_dataframe.return_value = pd.DataFrame(
        {"start_ts": [1], "end_ts": [2_000_000_001]}
    )
    with parser:
        assert parser.trace_length == 2.0
        processor.close.assert_not_called()
    processor.close.assert_called_once_with()
    with pytest.raises(RuntimeError, match="尚未初始化"):
        parser.click_transition()


@patch.object(trace_processor_handler, "TraceProcessor")
def test_trace_bounds_failure_closes_processor_before_context_entry(processor_cls, tmp_path):
    path = tmp_path / "case__AppClick.pftrace"
    path.touch()
    processor = processor_cls.return_value
    processor.query.side_effect = RuntimeError("trace_bounds SQL")
    result = parse_trace_file(path, {"metric": "click_transition"})
    assert result["success"] is False and "trace_bounds SQL" in result["error"]
    processor.close.assert_called_once_with()


@pytest.mark.parametrize("failure", ["serialize", "close"])
@patch.object(trace_analysis, "TraceParser")
def test_trace_result_fails_if_conversion_or_cleanup_fails(parser_cls, tmp_path, failure):
    config, = load_analysis_profile().trace["CameraPhoto"]
    context = parser_cls.return_value
    parser = context.__enter__.return_value
    parser.trace_start, parser.trace_end, parser.trace_length = 1, 2_000_000_001, 2.0
    item = Mock()
    item.to_dict.return_value = {"response_time": 100}
    if failure == "serialize":
        item.to_dict.side_effect = ValueError("serialize failed")
    else:
        context.__exit__.side_effect = OSError("close failed")
    parser.startup_transition.return_value = AnalyseResult(success=True, data=[item])

    result = parse_trace_file(tmp_path / "CameraPhoto.pftrace", config)

    parser.startup_transition.assert_called_once_with(from_app="com.hihonor.camera")
    context.__exit__.assert_called_once()
    assert result["success"] is False and result["data"] is None
    assert f"{failure} failed" in result["error"]
