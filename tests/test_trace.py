"""Fixture loading + source selection for `aeval.trace`. No live Logfire query."""

from __future__ import annotations

from pathlib import Path

from aeval.trace import (
    FixtureTraceSource,
    LogfireTraceSource,
    TraceRecord,
    _record_from_obj,
    make_source,
    since_to_interval,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "traces"


def test_fixture_source_normalizes():
    records = FixtureTraceSource(dir=FIXTURES).records()
    assert all(isinstance(r, TraceRecord) for r in records)
    assert {r.service for r in records} == {"support", "email"}
    err = next(r for r in records if r.trace_id == "t-email-error")
    assert err.error is True
    clean = next(r for r in records if r.trace_id == "t-support-clean")
    assert clean.error is False
    assert clean.duration_ms == 1200.0


def test_make_source_falls_back_to_fixtures_without_token():
    src = make_source(fixtures_dir=FIXTURES, read_token=None)
    assert isinstance(src, FixtureTraceSource)
    assert len(src.records()) == 4


def test_make_source_uses_logfire_with_token():
    # Constructed only — no network call (records() not invoked).
    src = make_source(fixtures_dir=FIXTURES, since="30d", read_token="lf-read-xxx")
    assert isinstance(src, LogfireTraceSource)
    assert src.read_token == "lf-read-xxx"
    assert src.window == "30 days"


def test_since_to_interval():
    assert since_to_interval("7d") == "7 days"
    assert since_to_interval("24h") == "24 hours"
    assert since_to_interval("30m") == "30 minutes"
    assert since_to_interval("2w") == "2 weeks"
    # Garbage -> safe default.
    assert since_to_interval("garbage") == "7 days"


def test_logfire_records_row_normalizes_seconds_and_json_attrs():
    # A Logfire `records` row: service under service_name, duration in seconds,
    # attributes as a dict (the str-JSON path is exercised by LogfireTraceSource).
    row = {
        "trace_id": "t1",
        "span_name": "email.classify",
        "service_name": "my-agents",
        "attributes": {"service": "email", "confidence": 0.9, "error": False},
        "duration": 1.5,
    }
    rec = _record_from_obj(row)
    assert rec.service == "email"  # attribute beats service_name
    assert rec.duration_ms == 1500.0


def test_service_name_used_when_no_service_attr():
    # No `service` attribute -> fall back to the OTel service_name.
    rec = _record_from_obj({"service_name": "router", "attributes": {"error": True}})
    assert rec.service == "router"
    assert rec.error is True
