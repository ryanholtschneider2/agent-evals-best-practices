"""Deterministic failure-pattern math + proposal parsing for `aeval.improve`.
No LLM, no I/O beyond loading the bundled fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from aeval.improve import (
    Proposals,
    build_report,
    cluster_prompts,
    dead_ends,
    error_rate,
    escalation_rate,
    low_confidence_rate,
    parse_proposals,
    per_service_breakdown,
)
from aeval.schema import CasesFile
from aeval.trace import FixtureTraceSource

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "traces"


@pytest.fixture
def records():
    return FixtureTraceSource(dir=FIXTURES).records()


# --- analysis ---------------------------------------------------------------


def test_fixture_count(records):
    assert len(records) == 4


def test_error_rate(records):
    # 1 errored turn (email_error) out of 4.
    assert error_rate(records) == 0.25


def test_escalation_rate_support(records):
    # 2 support turns, 1 escalated.
    assert escalation_rate(records, "support") == 0.5
    # No email turn carries an escalation flag.
    assert escalation_rate(records, "email") == 0.0


def test_low_confidence_rate_threshold(records):
    # Only the email_low_conf turn carries a confidence signal (0.55); the
    # errored turn has none. 0.55 < 0.8 -> 1.0; 0.55 !< 0.5 -> 0.0.
    assert low_confidence_rate(records, 0.8, "email") == 1.0
    assert low_confidence_rate(records, 0.5, "email") == 0.0


def test_dead_ends(records):
    # support escalation + email error; the low-confidence queued turn resolved.
    ids = sorted(r.trace_id for r in dead_ends(records))
    assert ids == ["t-email-error", "t-support-escalate"]


def test_cluster_prompts_groups_duplicates(records):
    clusters = cluster_prompts(records)
    assert len(clusters["support:support.ask"]) == 2
    assert len(clusters["email:support"]) == 2


def test_per_service_breakdown(records):
    bd = per_service_breakdown(records)
    assert bd["support"].escalations == 1
    assert bd["support"].error_rate == 0.0
    assert bd["email"].errors == 1
    assert bd["email"].error_rate == 0.5
    assert bd["email"].low_confidence == 1
    assert bd["support"].dead_ends == 1
    assert bd["email"].dead_ends == 1


def test_build_report_serializable(records):
    report = build_report(records)
    d = report.to_dict()
    assert d["total"] == 4
    assert d["error_rate"] == 0.25
    assert {"support", "email"} <= set(d["by_service"])
    # Clusters are ordered by descending size; both fixtures' clusters have 2.
    assert all(c["count"] == 2 for c in d["clusters"])
    assert len(d["dead_end_examples"]) == 2
    # The errored example carries its error_kind for the operator digest.
    err = next(e for e in d["dead_end_examples"] if e["trace_id"] == "t-email-error")
    assert "anthropic 500" in err["attributes"]["error_kind"]


def test_summary_lines_smoke(records):
    lines = build_report(records).summary_lines()
    assert lines[0].startswith("4 turns analyzed")
    assert any("support" in line for line in lines)


# --- proposal parsing -------------------------------------------------------

# Cases use evaluator kinds from aeval's OWN default registry so the round-trip
# is provable without a consuming project's evaluators.
CANNED = """Here is my analysis.

```json
{
  "recommendations": [
    "Support: add an explicit 'how to cancel' answer so the agent stops escalating it.",
    "Email: tighten the support-vs-billing boundary; low-confidence classifications are queued unnecessarily."
  ],
  "cases": [
    {
      "name": "cancel-no-escalate",
      "prompt": "How do I cancel?",
      "tier": "regression",
      "evaluators": [
        "responds-with-content",
        {"kind": "contains", "params": {"keyword": "cancel"}}
      ]
    },
    {
      "name": "route-billing",
      "prompt": "Subject: Charged twice\\n\\nYou billed me twice.",
      "tier": "regression",
      "evaluators": [{"kind": "regex", "params": {"pattern": "billing"}}]
    }
  ],
  "digest": "# Weekly agent digest\\n\\n2 dead-ends across 4 turns."
}
```

That's the proposal.
"""


def test_parse_recommendations_and_digest():
    p = parse_proposals(CANNED)
    assert isinstance(p, Proposals)
    assert len(p.recommendations) == 2
    assert p.recommendations[0].startswith("Support:")
    assert p.digest.startswith("# Weekly agent digest")


def test_parsed_cases_roundtrip_through_casesfile():
    p = parse_proposals(CANNED)
    assert len(p.cases.cases) == 2
    dumped = p.cases.model_dump()
    reloaded = CasesFile.model_validate(dumped)
    assert [c.name for c in reloaded.cases] == ["cancel-no-escalate", "route-billing"]


def test_garbage_reply_degrades_to_empty():
    p = parse_proposals("no json here, just prose")
    assert p.recommendations == []
    assert p.cases.cases == []
    assert p.digest == ""


def test_non_list_cases_degrade_to_empty():
    p = parse_proposals('{"cases": {"oops": "not a list"}, "digest": "x"}')
    assert p.cases.cases == []
    assert p.digest == "x"
