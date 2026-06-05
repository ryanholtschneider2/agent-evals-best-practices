"""Trace ingestion: normalize agent spans from Logfire (or fixtures) into a
flat `TraceRecord` the deterministic analyzer (`aeval.improve`) reads.

Product-agnostic: the service names + attribute keys are NOT hardcoded here.
`aeval.improve` reads attributes defensively (missing key -> unknown, never a
crash), so this module only has to deliver a uniform record shape from whatever
source is available.

Source selection (`make_source`): the Logfire Query API when a read token is
present, otherwise on-disk JSON fixtures so the analyzer (and a project's fast
gate) run with zero external dependencies.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class TraceRecord:
    """One normalized agent-turn span.

    `attributes` carries the emit<->read contract for whatever agents the
    consuming project instruments (e.g. `service`, `model`, `latency_ms`,
    `error`, `error_kind`, plus per-agent flags like `escalated`/`turn_count` or
    `category`/`confidence`/`action`). The analyzer reads them by name and
    tolerates absence — the names are a project-side convention, not fixed here.
    """

    trace_id: str
    span_name: str
    service: str
    attributes: dict[str, Any] = field(default_factory=dict)
    start: str = ""
    duration_ms: float = 0.0

    @property
    def error(self) -> bool:
        return bool(self.attributes.get("error", False))


def _record_from_obj(obj: dict[str, Any]) -> TraceRecord:
    """Build a TraceRecord from a loosely-typed dict (fixture row or query row).

    Accepts either a flat fixture row (service/attributes already at top level)
    or a Logfire `records` row (service under `service_name`, attrs under
    `attributes`). `service` prefers the explicit attribute over the OTel
    service_name so a single Logfire service can host multiple agents.
    """
    attributes = dict(obj.get("attributes") or {})
    service = str(attributes.get("service") or obj.get("service") or obj.get("service_name") or "")
    duration = obj.get("duration_ms")
    if duration is None and obj.get("duration") is not None:
        # Logfire `records.duration` is seconds; normalize to ms.
        duration = float(obj["duration"]) * 1000.0
    return TraceRecord(
        trace_id=str(obj.get("trace_id", "")),
        span_name=str(obj.get("span_name", "")),
        service=service,
        attributes=attributes,
        start=str(obj.get("start") or obj.get("start_timestamp") or ""),
        duration_ms=float(duration or 0.0),
    )


class TraceSource(Protocol):
    def records(self) -> list[TraceRecord]: ...


@dataclass
class FixtureTraceSource:
    """Load `*.json` trace rows from a directory. Each file is one record."""

    dir: Path

    def records(self) -> list[TraceRecord]:
        out: list[TraceRecord] = []
        for path in sorted(Path(self.dir).glob("*.json")):
            obj = json.loads(path.read_text(encoding="utf-8"))
            out.append(_record_from_obj(obj))
        return out


# Logfire's `records` table exposes the span name, OTel service, attributes
# json, start, and duration (seconds). We window on start_timestamp and only
# pull the agent spans (the analyzer ignores anything without a `service` attr).
_RECORDS_SQL = """
select trace_id, span_name, service_name, attributes, start_timestamp, duration
from records
where start_timestamp >= now() - interval '{window}'
order by start_timestamp desc
limit {limit}
"""


@dataclass
class LogfireTraceSource:
    """Read agent spans from the Logfire Query API (read token, SQL over
    `records`). Constructed cheaply; the network call only happens in
    `records()`, so a fast gate can import + build it without a token."""

    read_token: str
    window: str = "7 days"
    limit: int = 5000
    base_url: str = "https://logfire-api.pydantic.dev"

    def records(self) -> list[TraceRecord]:
        from logfire.query_client import LogfireQueryClient

        sql = _RECORDS_SQL.format(window=self.window, limit=self.limit)
        with LogfireQueryClient(read_token=self.read_token, base_url=self.base_url) as client:
            result = client.query_json_rows(sql=sql)
        rows = result.get("rows", []) if isinstance(result, dict) else result
        out: list[TraceRecord] = []
        for row in rows:
            attrs = row.get("attributes")
            if isinstance(attrs, str):
                try:
                    row = {**row, "attributes": json.loads(attrs)}
                except json.JSONDecodeError:
                    row = {**row, "attributes": {}}
            out.append(_record_from_obj(row))
        return out


# Map a relative `--since` (e.g. "7d", "24h", "30m") to a Postgres interval.
_UNIT = {"d": "days", "h": "hours", "m": "minutes", "w": "weeks"}


def since_to_interval(since: str) -> str:
    since = since.strip().lower()
    if since and since[-1] in _UNIT and since[:-1].isdigit():
        return f"{int(since[:-1])} {_UNIT[since[-1]]}"
    return "7 days"


def make_source(
    *,
    fixtures_dir: Path,
    since: str = "7d",
    read_token: str | None = None,
) -> TraceSource:
    """Pick Logfire when a read token is available, else the bundled fixtures.

    `read_token` defaults to `LOGFIRE_READ_TOKEN`; absent -> fixtures so the
    analyzer always runs (no-token demo path + a hermetic gate).
    """
    token = read_token if read_token is not None else os.environ.get("LOGFIRE_READ_TOKEN")
    if token:
        return LogfireTraceSource(read_token=token, window=since_to_interval(since))
    return FixtureTraceSource(dir=fixtures_dir)
