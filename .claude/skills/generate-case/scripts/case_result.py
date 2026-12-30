#!/usr/bin/env python3
"""Read one EXFW schema-v2/v3 snapshot; never discover files or contact devices.

Usage: python case_result.py session_result.json --nodeid 'path.py::test' [--round N]
Exit 0 means the diagnostic was read, NOT that the case passed. See outcome.
Exit 2 means invalid input, a missing exact match, or an ambiguous selection.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys


TEXT_LIMIT = 480
TAIL_COUNT = 5
ITEM_LIMIT = 12
IDENTITY_LIMIT = 4096
PHASE_HEADER = re.compile(r"^\[(setup|call|teardown)\]\r?$", re.MULTILINE)


def short(value, limit=TEXT_LIMIT):
    """Bound arbitrary scalar text; never stringify entire nested log objects."""
    if not isinstance(value, (str, int, float, bool)) and value is not None:
        return "<non-scalar omitted>"
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + "... [truncated]"
    return value


def fields(value, names):
    return {name: short(value[name]) for name in names if name in value}


def emit(value, stream=sys.stdout):
    print(json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
          file=stream)


def fail(message, **details):
    emit({"error": message, **details}, sys.stderr)
    return 2


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("round must be a positive integer")
    return number


def select(session, nodeid, round_no):
    if isinstance(session, dict) and type(session.get("schema_version")) is int and session["schema_version"] == 3:
        if session.get("artifact_layout") != "case" or "rounds" in session:
            raise ValueError("schema_version 3 requires case artifact_layout without rounds")
        cases = session.get("cases")
        if not isinstance(cases, list) or any(not isinstance(case, dict) for case in cases):
            raise ValueError("cases must be a list of objects")
        for case in cases:
            for key in ("round", "repeat"):
                if key in case and (type(case[key]) is not int or case[key] < 1):
                    raise ValueError("round and repeat must be positive integers when present")
        return [(case.get("round"), case) for case in cases
                if case.get("nodeid") == nodeid and
                (round_no is None or case.get("round") == round_no)]
    if not isinstance(session, dict) or session.get("schema_version") != 2:
        raise ValueError("expected EXFW session_result schema_version 2 or 3")
    rounds = session.get("rounds")
    if not isinstance(rounds, list):
        raise ValueError("rounds must be a list")
    matches = []
    seen_rounds = set()
    for item in rounds:
        if not isinstance(item, dict):
            raise ValueError("each round must be an object")
        number = item.get("round")
        if type(number) is not int or number < 1 or number in seen_rounds:
            raise ValueError("round numbers must be unique positive integers")
        seen_rounds.add(number)
        cases = item.get("cases")
        if not isinstance(cases, list) or any(not isinstance(c, dict) for c in cases):
            raise ValueError("each round must contain a cases list of objects")
        matches.extend((number, case) for case in cases
                       if case.get("nodeid") == nodeid and
                       (round_no is None or number == round_no))
    return matches


def summarize(session, number, case, source):
    outcome = case.get("outcome")
    if not isinstance(outcome, str) or not outcome:
        raise ValueError("selected case has no outcome")
    failure = case.get("failure")
    if failure is not None and not isinstance(failure, dict):
        raise ValueError("selected case failure must be an object or null")
    steps = case.get("steps", [])
    artifacts = case.get("artifacts", {})
    longrepr = case.get("longrepr") or ""
    if not isinstance(steps, list) or any(not isinstance(s, dict) for s in steps):
        raise ValueError("selected case steps must be a list of objects")
    if not isinstance(artifacts, dict) or not isinstance(longrepr, str):
        raise ValueError("selected case artifacts/longrepr have invalid types")

    # case_results.py combines failed reports as [setup]/[call]/[teardown].
    # Only these explicit sections are evidence of additional failed phases.
    headers = list(PHASE_HEADER.finditer(longrepr))
    phases = [match.group(1) for match in headers]
    cleanup = []
    for index, match in enumerate(headers):
        if match.group(1) == "teardown":
            end = headers[index + 1].start() if index + 1 < len(headers) else len(longrepr)
            cleanup.append({"source": "longrepr:[teardown]",
                            "excerpt": short(longrepr[match.end():end].strip(), 800)})
    if failure and failure.get("phase") == "teardown" and not cleanup:
        cleanup.append({"source": "failure", **fields(
            failure, ("phase", "type", "message", "file", "line", "code"))})
    phase = failure.get("phase") if failure else None
    if phase and phase not in phases:
        phases.insert(0, phase)
    first_failure = fields(failure, ("phase", "type", "message", "file", "line", "code")) if failure else None
    if not first_failure and outcome in ("failed", "error") and longrepr:
        first_failure = {"source": "longrepr (no structured failure)",
                         "excerpt": short(longrepr, 800)}
    artifact_names = sorted(artifacts)[:ITEM_LIMIT]
    extensions = case.get("extensions")
    dynamic = extensions.get("dynamic_model") if isinstance(extensions, dict) else None
    dynamic = dynamic if isinstance(dynamic, dict) else {}
    scene = dynamic.get("failure_scene")
    stats = dynamic.get("action_stats")
    capture = dynamic.get("capture")
    errors = capture.get("errors") if isinstance(capture, dict) else None
    session_ext = session.get("extensions")
    model = session_ext.get("dynamic_model") if isinstance(session_ext, dict) else None
    enabled = model.get("capture_enabled") if isinstance(model, dict) else None
    result = {
        "source": str(source),
        "schema_version": session["schema_version"],
        "testbed": short(session.get("testbed")),
        "round": number,
        "nodeid": case["nodeid"],
        "case_id": short(case.get("case_id")),
        "outcome": short(outcome),
        "phase": short(phase),
        "recorded_failure_phases": [short(p) for p in phases[:ITEM_LIMIT]],
        "first_failure": first_failure,
        "duration": short(case.get("duration")),
        "steps_tail": [fields(s, ("index", "description", "timestamp")) for s in steps[-TAIL_COUNT:]],
        "steps_omitted": max(0, len(steps) - TAIL_COUNT),
        "cleanup_errors": cleanup[:ITEM_LIMIT],
        "cleanup_errors_omitted": max(0, len(cleanup) - ITEM_LIMIT),
        "action_stats": {short(k): short(v) for k, v in list(stats.items())[:ITEM_LIMIT]}
                        if isinstance(stats, dict) else None,
        "capture_enabled": enabled if isinstance(enabled, bool) else None,
        "capture_errors": [fields(item, ("name", "stage", "trace", "error"))
                           for item in errors[:ITEM_LIMIT] if isinstance(item, dict)]
                          if isinstance(errors, list) else None,
        "capture_errors_omitted": max(0, len(errors) - ITEM_LIMIT) if isinstance(errors, list) else 0,
        "failure_scene": fields(scene, ("package", "activity", "screenshot")) if isinstance(scene, dict) else None,
        "artifacts": {
            "output_dir": short(session.get("output_dir"), IDENTITY_LIMIT),
            "paths": {short(k): short(artifacts[k], IDENTITY_LIMIT) for k in artifact_names},
            "paths_omitted": max(0, len(artifacts) - ITEM_LIMIT),
        },
        "session_finished": session.get("stopped_at") is not None,
        "session_exitstatus": short(session.get("exitstatus")),
    }
    if session["schema_version"] == 3:
        if number is None:
            del result["round"]
        if "repeat" in case:
            result["repeat"] = case["repeat"]
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session_result", type=Path, help="explicit session_result.json path")
    parser.add_argument("--nodeid", required=True, help="complete exact pytest nodeid")
    parser.add_argument("--round", dest="round_no", type=positive_int)
    args = parser.parse_args(argv)
    if not args.nodeid or len(args.nodeid) > IDENTITY_LIMIT:
        return fail("nodeid must contain 1..4096 characters")
    source = args.session_result.absolute()
    if len(str(source)) > IDENTITY_LIMIT:
        return fail("input path exceeds 4096 characters")
    try:
        with source.open("r", encoding="utf-8-sig") as handle:
            session = json.load(handle, parse_constant=lambda value: reject_constant(value))
        matches = select(session, args.nodeid, args.round_no)
        if not matches:
            return fail("no exact nodeid match in the requested round(s)",
                        nodeid=args.nodeid, round=args.round_no)
        if len(matches) != 1:
            candidates = [{"round": number, "outcome": short(case.get("outcome"))}
                          for number, case in matches[:ITEM_LIMIT]]
            return fail("ambiguous exact nodeid; specify --round N; duplicate matches within a round cannot be selected",
                        nodeid=args.nodeid, candidates=candidates,
                        candidates_omitted=max(0, len(matches) - ITEM_LIMIT))
        number, case = matches[0]
        emit(summarize(session, number, case, source))
        return 0
    except (OSError, UnicodeError, ValueError, RecursionError) as error:
        return fail(short(str(error)))


def reject_constant(value):
    raise ValueError(f"invalid JSON numeric constant: {value}")


if __name__ == "__main__":
    sys.exit(main())
