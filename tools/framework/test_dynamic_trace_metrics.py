"""用内存查询结果区分无目标事件、缺少指标和 SQL 执行失败。"""

from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from exfw.models.dynamic.analyse.engine.trace.models.click_transition_data import ClickTransitionData
from exfw.models.dynamic.analyse.engine.trace.parsers import (
    ClickTransition,
    ExitAnimation,
    StartupTransition,
)
from exfw.models.dynamic.analyse.engine.trace.parsers.utils.frames import animator_fps
from exfw.models.dynamic.analyse.engine.trace.parsers.utils.thread_state import StateQuery


MS = 1_000_000


def analyser(parser, **responses):
    context = SimpleNamespace(
        tp=Mock(), table_handler=Mock(), device_brand="Honor", trace_start=1, trace_end=500 * MS
    )
    obj = parser(context)
    obj.sqls = Mock(spec=obj.sqls)
    # 以 SQL 方法名提供结果，未提供的查询正常返回零行。
    for name in responses:
        getattr(obj.sqls, name).return_value = name

    def query(sql):
        response = responses.get(sql)
        if isinstance(response, Exception):
            raise response
        return pd.DataFrame(response)

    obj.tp.query.side_effect = query
    return obj


def startup(end=160 * MS, **overrides):
    responses = {
        "query_process_upid": {"upid": [7]},
        "query_android_startups": {
            "package": ["app"], "ts": [60 * MS], "ts_end": [end],
            "startup_id": [1], "startup_type": ["cold"],
        },
        "query_deliver_input": {"slice_ts": [50 * MS], "slice_te": [51 * MS]},
        "pre_start_anim": {"slice_ts": [70 * MS], "slice_te": [200 * MS]},
        "query_range_timelines": {"sf_te": [80 * MS, 90 * MS]},
    }
    return analyser(StartupTransition, **(responses | overrides))


def exit_animation(**overrides):
    responses = {
        "query_exit_desktop": {
            "package": ["launcher"], "upid": [7], "ts": [60 * MS], "ts_end": [160 * MS]
        },
        "query_exit_animation_flag": {"ts": [70 * MS], "te": [200 * MS]},
        "query_range_timelines": {"sf_te": [80 * MS, 90 * MS]},
    }
    return analyser(ExitAnimation, **(responses | overrides))


@pytest.mark.parametrize("missing", ["query_process_upid", "query_android_startups", "query_deliver_input"])
def test_no_matching_startup_is_an_empty_success(missing):
    parser = startup(**{missing: []})
    result = parser.analyse()
    assert result.success and result.data == []
    parser.table_handler.table_launcher_actual_timelines.assert_not_called()


def test_startup_measures_response_and_launching_independently():
    no_animator = startup(pre_start_anim=[])
    missing_response = no_animator.analyse().data[0]
    assert (missing_response.response_time, missing_response.spend_time) == (None, 100)
    no_animator.table_handler.table_launcher_actual_timelines.assert_not_called()
    no_frames = startup(query_range_timelines=[]).analyse().data[0]
    assert (no_frames.response_time, no_frames.spend_time) == (None, 100)
    missing_spend = startup(end=-1).analyse().data[0]
    assert (missing_spend.response_time, missing_spend.spend_time) == (30, None)
    assert startup(end=-1, query_range_timelines=[]).analyse().data == []


def test_startup_does_not_count_an_unmatched_touch_as_spend():
    parser = startup(pre_start_anim={"slice_ts": [40 * MS], "slice_te": [200 * MS]})
    assert parser.analyse().data == []


@pytest.mark.parametrize("make_parser", [startup, exit_animation])
def test_timeline_query_error_fails_the_metric(make_parser):
    result = make_parser(query_range_timelines=RuntimeError("timeline SQL")).analyse()
    assert not result.success and "timeline SQL" in result.error


@pytest.mark.parametrize("make_parser", [startup, exit_animation])
def test_animation_ranges_keep_positive_frame_intervals_in_ms(make_parser):
    result = make_parser(
        query_vsync_sf={"ts": [80 * MS, 88 * MS]},
        quick_transaction={
            "apply_ts": [v * MS for v in (30, 70, 80, 80, 201)],
            "apply_te": [v * MS for v in (35, 72, 83, 83, 202)],
        },
    ).analyse()
    item, = result.data
    assert item.animator_fps == 120
    assert item.animation_frames == [10.0] and item.transaction_frames == [11.0]


@pytest.mark.parametrize("make_parser", [startup, exit_animation])
def test_optional_queries_do_not_drop_main_metrics(make_parser):
    parser = make_parser(
        query_vsync_sf=RuntimeError("vsync SQL"), quick_transaction=RuntimeError("transaction SQL")
    )
    parser.table_handler.table_launch_thread_state_io_wait_dur_sum.side_effect = RuntimeError("threads")
    result = parser.analyse()
    assert result.success
    item, = result.data
    assert item.animation_frames == [10.0] and item.transaction_frames == []
    assert item.animator_fps is None
    if make_parser is startup:
        assert (item.response_time, item.spend_time, item.thread_states) == (30, 100, {})


def test_exit_needs_at_least_one_frame_interval():
    result = exit_animation(query_range_timelines={"sf_te": [80 * MS]}).analyse()
    assert result.success and result.data == []


def test_click_missing_input_keeps_existing_launching_fallback():
    parser = analyser(ClickTransition, query_all_deliver=[])
    parser._get_launching_activity = Mock(return_value=[
        ClickTransitionData(new_process="com.android.settings", resume_ts=ts + MS,
                            launching_ts=ts, launching_te=ts + 70 * MS)
        for ts in (50 * MS, 200 * MS)
    ])
    result = parser.analyse()
    assert [(v.op_start, v.response_time, v.wmshell) for v in result.data] == [
        (None, 70, False), (None, 70, False)
    ]
    parser.sqls.query_all_deliver.assert_called_once()


@pytest.mark.parametrize("samples, expected", [
    ([], None), ([1], None), ([1, 1], None), ([1, 9, 25], 120), ([1, 6], 185)
])
def test_vsync_requires_positive_intervals_and_keeps_highest_tie(samples, expected):
    parser = analyser(StartupTransition, query_vsync_sf={"ts": [v * MS for v in samples]})
    assert animator_fps(parser.tp, parser.sqls, 0, 100 * MS) == expected


def test_thread_state_distinguishes_no_samples_from_observed_zero():
    df = pd.DataFrame({"state": ["Running"], "total_dur": [18 * MS], "io_wait": [0]})
    assert StateQuery._build_main_thread_state_result(df.iloc[:0]) == {}
    states = StateQuery._build_main_thread_state_result(df)
    assert states["running_dur_ns"] == 18 * MS
    assert states["uninterruptible_io_sleep_dur_ns"] == 0
