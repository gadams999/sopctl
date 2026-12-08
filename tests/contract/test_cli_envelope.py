"""Contract tests for the CLI output shapes (T019).

The one-shot ``sopctl.result/v1`` envelope and the NDJSON
``sopctl.event/v1`` events must validate against the shapes in
contracts/cli.md § Output, and every sopctl exception class must map to
its exit code (contracts/cli.md § Exit codes, FR-034).

The JSON Schemas below mirror the contract document; if the contract
changes, these schemas change with it.
"""

from __future__ import annotations

import io
import json

import jsonschema
import pytest

from sopctl import __version__
from sopctl.cli.render import (
    JsonStreamSink,
    Renderer,
    RenderOptions,
    error_entry,
    render_exit_code,
    result_envelope,
)
from sopctl.core.errors import (
    EXIT_INTERRUPTED,
    EXIT_OPERATION_FAILED,
    EXIT_SAFETY_REFUSAL,
    EXIT_UNREACHABLE,
    EXIT_VALIDATION_FAILED,
    Interrupted,
    OperationFailed,
    SafetyRefusal,
    Unreachable,
    ValidationFailed,
)
from sopctl.core.events import EventSink
from sopctl.core.models.check import CheckReport, CheckResult, CheckStatus, ReportKind

# --- schemas mirroring contracts/cli.md § Output -------------------------

RESULT_SCHEMA = {
    "type": "object",
    "required": ["schema", "command", "ok", "sopctl_version", "project", "result", "errors"],
    "properties": {
        "schema": {"const": "sopctl.result/v1"},
        "command": {"type": "string"},
        "ok": {"type": "boolean"},
        "sopctl_version": {"type": "string"},
        "project": {
            "anyOf": [
                {"type": "null"},
                {
                    "type": "object",
                    "required": ["name", "environment"],
                    "properties": {
                        "name": {"type": "string"},
                        "environment": {"type": "string"},
                    },
                },
            ]
        },
        "result": {},
        "errors": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["code", "message", "field"],
                "properties": {
                    "code": {"type": "string"},
                    "message": {"type": "string"},
                    "field": {"type": ["string", "null"]},
                },
            },
        },
    },
}

EVENT_BASE = {
    "type": "object",
    "required": ["schema", "ts", "type"],
    "properties": {
        "schema": {"const": "sopctl.event/v1"},
        "ts": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"},
        "type": {"enum": ["stage", "log", "warning", "confirm_required", "result"]},
    },
}

EVENT_SCHEMAS = {
    "stage": {
        "allOf": [
            EVENT_BASE,
            {
                "required": ["stage", "status"],
                "properties": {"stage": {"type": "string"}, "status": {"type": "string"}},
            },
        ],
    },
    "log": {
        "allOf": [
            EVENT_BASE,
            {
                "required": ["source", "line"],
                "properties": {"source": {"type": "string"}, "line": {"type": "string"}},
            },
        ],
    },
    "warning": {
        "allOf": [
            EVENT_BASE,
            {
                "required": ["code", "message"],
                "properties": {"code": {"type": "string"}, "message": {"type": "string"}},
            },
        ],
    },
    "confirm_required": {
        "allOf": [
            EVENT_BASE,
            {"required": ["summary"], "properties": {"summary": {"type": "object"}}},
        ],
    },
    # The result event is shaped like the one-shot object (minus the schema
    # line, which is the event schema), plus ts and type.
    "result": {
        "allOf": [
            EVENT_BASE,
            {
                "required": ["command", "ok", "sopctl_version", "project", "result", "errors"],
                "properties": {
                    "command": {"type": "string"},
                    "ok": {"type": "boolean"},
                    "sopctl_version": {"type": "string"},
                    "project": {},
                    "result": {},
                    "errors": {"type": "array"},
                },
            },
        ]
    },
}

CHECK_REPORT_SCHEMA = {
    "type": "object",
    "required": ["kind", "ok", "summary", "results"],
    "properties": {
        "kind": {"enum": ["doctor", "verify"]},
        "ok": {"type": "boolean"},
        "summary": {
            "type": "object",
            "required": ["pass", "warn", "fail", "skip"],
            "properties": {
                k: {"type": "integer", "minimum": 0} for k in ("pass", "warn", "fail", "skip")
            },
        },
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "title", "status", "reason", "fix", "details", "duration_ms"],
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "status": {"enum": ["pass", "warn", "fail", "skip"]},
                    "reason": {"type": ["string", "null"]},
                    "fix": {"type": ["string", "null"]},
                    "details": {},
                    "duration_ms": {"type": "integer", "minimum": 0},
                },
            },
        },
    },
}


def _doctor_report() -> CheckReport:
    return CheckReport(
        kind=ReportKind.DOCTOR,
        results=[
            CheckResult(id="storage.locking", title="state lock free", status=CheckStatus.PASS),
            CheckResult(
                id="auth.key",
                title="auth key valid",
                status=CheckStatus.WARN,
                reason="expires in 2 days",
                details={"days_left": 2},
            ),
        ],
    )


def _validate(instance, schema) -> None:
    jsonschema.validate(instance, schema)


# --- one-shot envelope ----------------------------------------------------


def test_one_shot_envelope_validates() -> None:
    envelope = result_envelope(
        "doctor",
        False,
        result=_doctor_report(),
        errors=[{"code": "check_failed", "message": "storage.locking failed", "field": None}],
        project={"name": "demo", "environment": "dev"},
    )
    _validate(envelope, RESULT_SCHEMA)
    assert envelope["schema"] == "sopctl.result/v1"
    assert envelope["command"] == "doctor"
    assert envelope["sopctl_version"] == __version__


def test_one_shot_envelope_is_json_round_trippable() -> None:
    envelope = result_envelope("version", True, result={"image": "0.1.0"})
    assert json.loads(json.dumps(envelope)) == envelope


def test_finish_writes_exactly_one_object_on_stdout_json() -> None:
    stdout = io.StringIO()
    renderer = Renderer(RenderOptions(json=True), stdout=stdout, stderr=io.StringIO())
    renderer.finish("doctor", True, result=_doctor_report())
    lines = stdout.getvalue().splitlines()
    assert len(lines) == 1
    _validate(json.loads(lines[0]), RESULT_SCHEMA)


def test_finish_human_mode_writes_no_json_to_stdout() -> None:
    stdout = io.StringIO()
    renderer = Renderer(stdout=stdout, stderr=io.StringIO())
    renderer.finish("doctor", True)
    with pytest.raises(json.JSONDecodeError):
        json.loads(stdout.getvalue())


# --- NDJSON events ---------------------------------------------------------


def _stream_all() -> list[dict]:
    stdout = io.StringIO()
    sink = JsonStreamSink("up", project={"name": "demo", "environment": "dev"})
    assert isinstance(sink, EventSink)
    import sys

    real = sys.stdout
    sys.stdout = stdout
    try:
        sink.stage("doctor", "running")
        sink.log("terraform", "module.k8s: Creating...")
        sink.warning("doctor_skipped", "--skip-doctor in use")
        sink.confirm_required({"summary": {"changes": 3}})
        sink.stage("apply", "done")
        sink.result(True, result={"applied": True})
    finally:
        sys.stdout = real
    events = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert len(events) == 6
    return events


def test_ndjson_events_validate_and_keep_order() -> None:
    events = _stream_all()
    for payload in events:
        _validate(payload, EVENT_SCHEMAS[payload["type"]])
    assert [e["type"] for e in events] == [
        "stage",
        "log",
        "warning",
        "confirm_required",
        "stage",
        "result",
    ]


def test_last_event_is_result_shaped_like_the_one_shot_object() -> None:
    events = _stream_all()
    last = events[-1]
    assert last["type"] == "result"
    for key in ("command", "ok", "sopctl_version", "project", "result", "errors"):
        assert key in last
    assert last["ok"] is True
    assert last["result"] == {"applied": True}


def test_streaming_json_writes_one_line_per_event() -> None:
    # Each event is a single line: NDJSON, not pretty-printed JSON.
    events = _stream_all()
    assert all(isinstance(e, dict) for e in events)
    assert all("\n" not in json.dumps(e) for e in events)


def test_doctor_result_validates_against_check_report_shape() -> None:
    envelope = result_envelope("doctor", True, result=_doctor_report())
    _validate(envelope["result"], CHECK_REPORT_SCHEMA)


# --- redaction (FR-035): every string in every event -----------------------


def test_every_event_string_passes_the_redactor(canary_secrets) -> None:
    canary = canary_secrets[0]
    events = _stream_all()  # baseline still validates
    for payload in events:
        _validate(payload, EVENT_SCHEMAS[payload["type"]])

    stdout = io.StringIO()
    sink = JsonStreamSink("run")
    import sys

    real = sys.stdout
    sys.stdout = stdout
    try:
        sink.log("sbatch", f"job submitted with key {canary}")
        sink.stage("upload", "running")
        sink.confirm_required({"summary": {"secret": canary}})
        sink.result(False, result={"token": canary}, errors=[])
    finally:
        sys.stdout = real
    blob = stdout.getvalue()
    assert canary not in blob
    for payload in [json.loads(line) for line in blob.splitlines()]:
        _validate(payload, EVENT_SCHEMAS[payload["type"]])


def test_envelope_strings_pass_the_redactor(canary_secrets) -> None:
    canary = canary_secrets[0]
    envelope = result_envelope(
        "up",
        False,
        result={"message": f"apply failed for {canary}"},
        errors=[error_entry(OperationFailed(canary))],
    )
    assert canary not in json.dumps(envelope)
    _validate(envelope, RESULT_SCHEMA)


# --- exit codes (FR-034): each exception class maps to its code -------------


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (OperationFailed("boom"), EXIT_OPERATION_FAILED),
        (ValidationFailed("bad", field="cluster.nodes", line=1), EXIT_VALIDATION_FAILED),
        (SafetyRefusal("nope"), EXIT_SAFETY_REFUSAL),
        (Unreachable("down"), EXIT_UNREACHABLE),
        (Interrupted("SIGINT"), EXIT_INTERRUPTED),
    ],
)
def test_exception_class_maps_to_its_exit_code(error, code: int) -> None:
    assert render_exit_code(error) == code


def test_unexpected_exception_maps_to_exit_1() -> None:
    assert render_exit_code(RuntimeError("boom")) == EXIT_OPERATION_FAILED
    assert error_entry(RuntimeError("boom"))["code"] == "unexpected_error"


def test_error_entry_carries_code_message_and_field() -> None:
    entry = error_entry(ValidationFailed("not an integer", field="cluster.nodes", line=4))
    assert entry == {
        "code": "validation_failed",
        "message": "cluster.nodes (line 4): not an integer",
        "field": "cluster.nodes",
    }
    _validate(result_envelope("plan", False, errors=[entry]), RESULT_SCHEMA)


def test_fail_emits_one_envelope_and_returns_the_exit_code() -> None:
    stdout = io.StringIO()
    renderer = Renderer(RenderOptions(json=True), stdout=stdout, stderr=io.StringIO())
    code = renderer.fail(SafetyRefusal("identity mismatch"), command="up")
    assert code == EXIT_SAFETY_REFUSAL
    lines = stdout.getvalue().splitlines()
    assert len(lines) == 1
    envelope = json.loads(lines[0])
    _validate(envelope, RESULT_SCHEMA)
    assert envelope["ok"] is False
    assert envelope["errors"][0]["code"] == "safety_refusal"


def test_fail_human_mode_prints_nothing_on_stdout() -> None:
    stdout, stderr = io.StringIO(), io.StringIO()
    renderer = Renderer(stdout=stdout, stderr=stderr)
    code = renderer.fail(Unreachable("login node down"))
    assert code == EXIT_UNREACHABLE
    assert stdout.getvalue() == ""
    assert "login node down" in stderr.getvalue()
