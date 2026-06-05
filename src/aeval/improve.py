"""Deterministic failure-pattern analysis + proposal parsing over normalized
`TraceRecord`s (`aeval.trace`).

Two halves, both pure (no LLM, no I/O) so they are the primary unit-test target:

1. **Analysis** — `error_rate` / `escalation_rate` / `low_confidence_rate` /
   `dead_ends` / `cluster_prompts` / `per_service_breakdown` / `build_report`.
   These compute every rate / cluster / breakdown so a (expensive,
   non-deterministic) proposal step only has to summarize an already-trustworthy
   `FailureReport`.
2. **Proposal parsing** — `parse_proposals(text)` maps a model reply to a
   `Proposals` object. The cases list is validated through `aeval.schema.CasesFile`
   so anything returned is guaranteed loadable by an eval runner. The live LLM
   call that *produces* `text` is the consuming project's concern (its agent
   roster + evaluator kinds are project-specific); this module only parses.

Span attributes are read defensively — a missing key is treated as unknown,
never a crash — because the emit side (the instrumented agents) and this read
side evolve independently.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field

from aeval.schema import CasesFile
from aeval.trace import TraceRecord

# An agent turn is a "dead end" (the agent could not resolve the user) when it
# errored, escalated to a human, or dropped/errored the inbound message.
DEAD_END_ACTIONS = {"dropped", "errored"}
DEFAULT_LOW_CONFIDENCE = 0.8


def _rate(num: int, denom: int) -> float:
    return num / denom if denom else 0.0


def error_rate(records: list[TraceRecord]) -> float:
    return _rate(sum(1 for r in records if r.error), len(records))


def _by_service(records: list[TraceRecord], service: str) -> list[TraceRecord]:
    return [r for r in records if r.service == service]


def escalation_rate(records: list[TraceRecord], service: str = "support") -> float:
    scoped = _by_service(records, service)
    return _rate(sum(1 for r in scoped if bool(r.attributes.get("escalated"))), len(scoped))


def low_confidence_rate(
    records: list[TraceRecord],
    threshold: float = DEFAULT_LOW_CONFIDENCE,
    service: str = "email",
) -> float:
    # Denominator is records that actually carry a confidence signal.
    scoped = [r for r in _by_service(records, service) if "confidence" in r.attributes]
    return _rate(
        sum(1 for r in scoped if float(r.attributes["confidence"]) < threshold),
        len(scoped),
    )


def is_dead_end(record: TraceRecord) -> bool:
    if record.error or bool(record.attributes.get("escalated")):
        return True
    return str(record.attributes.get("action", "")) in DEAD_END_ACTIONS


def dead_ends(records: list[TraceRecord]) -> list[TraceRecord]:
    return [r for r in records if is_dead_end(r)]


def cluster_key(record: TraceRecord) -> str:
    """Stable grouping key: service + the most specific dimension available
    (the `category` attribute, else the span name)."""
    facet = record.attributes.get("category") or record.span_name or "?"
    return f"{record.service or '?'}:{facet}"


def cluster_prompts(records: list[TraceRecord]) -> dict[str, list[TraceRecord]]:
    """Group records by `cluster_key`, ordered by descending cluster size so the
    recurring patterns surface first."""
    groups: dict[str, list[TraceRecord]] = defaultdict(list)
    for r in records:
        groups[cluster_key(r)].append(r)
    return dict(sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])))


@dataclass
class ServiceStats:
    service: str
    count: int
    errors: int
    error_rate: float
    escalations: int
    escalation_rate: float
    low_confidence: int
    low_confidence_rate: float
    dead_ends: int

    def to_dict(self) -> dict:
        return {
            "service": self.service,
            "count": self.count,
            "errors": self.errors,
            "error_rate": round(self.error_rate, 4),
            "escalations": self.escalations,
            "escalation_rate": round(self.escalation_rate, 4),
            "low_confidence": self.low_confidence,
            "low_confidence_rate": round(self.low_confidence_rate, 4),
            "dead_ends": self.dead_ends,
        }


def per_service_breakdown(
    records: list[TraceRecord], low_confidence_threshold: float = DEFAULT_LOW_CONFIDENCE
) -> dict[str, ServiceStats]:
    services = sorted({r.service for r in records if r.service})
    out: dict[str, ServiceStats] = {}
    for svc in services:
        scoped = _by_service(records, svc)
        escal = sum(1 for r in scoped if bool(r.attributes.get("escalated")))
        conf = [r for r in scoped if "confidence" in r.attributes]
        low = sum(1 for r in conf if float(r.attributes["confidence"]) < low_confidence_threshold)
        out[svc] = ServiceStats(
            service=svc,
            count=len(scoped),
            errors=sum(1 for r in scoped if r.error),
            error_rate=error_rate(scoped),
            escalations=escal,
            escalation_rate=_rate(escal, len(scoped)),
            low_confidence=low,
            low_confidence_rate=_rate(low, len(conf)),
            dead_ends=len(dead_ends(scoped)),
        )
    return out


@dataclass
class FailureReport:
    """The deterministic summary the proposal step consumes (and an operator
    digest renders). Fully serializable; no records-by-reference leak out."""

    total: int
    error_rate: float
    by_service: dict[str, ServiceStats]
    clusters: list[tuple[str, int]] = field(default_factory=list)
    dead_end_examples: list[dict] = field(default_factory=list)
    low_confidence_threshold: float = DEFAULT_LOW_CONFIDENCE

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "error_rate": round(self.error_rate, 4),
            "low_confidence_threshold": self.low_confidence_threshold,
            "by_service": {k: v.to_dict() for k, v in self.by_service.items()},
            "clusters": [{"key": k, "count": n} for k, n in self.clusters],
            "dead_end_examples": self.dead_end_examples,
        }

    def summary_lines(self) -> list[str]:
        lines = [f"{self.total} turns analyzed, error rate {self.error_rate:.0%}."]
        for svc, st in self.by_service.items():
            parts = [f"{st.count} turns", f"{st.error_rate:.0%} errors"]
            if st.escalations:
                parts.append(f"{st.escalation_rate:.0%} escalated")
            if st.low_confidence:
                parts.append(f"{st.low_confidence_rate:.0%} low-confidence")
            parts.append(f"{st.dead_ends} dead-ends")
            lines.append(f"  {svc}: " + ", ".join(parts))
        return lines


def _dead_end_example(record: TraceRecord) -> dict:
    keep = ("category", "confidence", "action", "escalated", "error_kind", "model")
    attrs = {k: record.attributes[k] for k in keep if k in record.attributes}
    return {
        "trace_id": record.trace_id,
        "service": record.service,
        "span_name": record.span_name,
        "attributes": attrs,
    }


def build_report(
    records: list[TraceRecord],
    low_confidence_threshold: float = DEFAULT_LOW_CONFIDENCE,
    max_examples: int = 20,
) -> FailureReport:
    breakdown = per_service_breakdown(records, low_confidence_threshold)
    clusters = [(k, len(v)) for k, v in cluster_prompts(records).items()]
    examples = [_dead_end_example(r) for r in dead_ends(records)[:max_examples]]
    return FailureReport(
        total=len(records),
        error_rate=error_rate(records),
        by_service=breakdown,
        clusters=clusters,
        dead_end_examples=examples,
        low_confidence_threshold=low_confidence_threshold,
    )


# ---------------------------------------------------------------------------
# Proposal parsing (pure). The LLM call that produces the model reply lives in
# the consuming project (its system prompt names the agents + evaluator kinds);
# this parser just turns that reply into validated `Proposals`.
# ---------------------------------------------------------------------------


@dataclass
class Proposals:
    recommendations: list[str] = field(default_factory=list)
    cases: CasesFile = field(default_factory=lambda: CasesFile(cases=[]))
    digest: str = ""


def _extract_json(text: str) -> dict:
    """Pull the JSON object out of a model reply (tolerates ```json fences and
    surrounding prose). Returns {} when nothing parses."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else None
    if candidate is None:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        candidate = m.group(0) if m else None
    if candidate is None:
        return {}
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def parse_proposals(text: str) -> Proposals:
    """Map a model reply to `Proposals`. Invalid/absent fields degrade to empty;
    the cases list is validated through `CasesFile` so anything returned is
    guaranteed loadable by an eval runner."""
    data = _extract_json(text)
    recommendations = [str(r).strip() for r in data.get("recommendations", []) if str(r).strip()]
    raw_cases = data.get("cases", [])
    cases = (
        CasesFile.model_validate({"cases": raw_cases})
        if isinstance(raw_cases, list)
        else CasesFile(cases=[])
    )
    digest = str(data.get("digest", "")).strip()
    return Proposals(recommendations=recommendations, cases=cases, digest=digest)
