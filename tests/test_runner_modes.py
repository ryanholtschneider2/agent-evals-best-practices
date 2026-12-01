"""run_suite runtime, check modes, groups, repeats, stored outputs, and the
llm-points evaluator. No LLM: the matcher is replaced with a keyword stub."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from aeval.judges import points as points_mod
from aeval.runner import run_suite

CASES = {
    "cases": [
        {
            "name": "finds-both",
            "prompt": "review A",
            "metadata": {
                "split": "heldout",
                "expected_points": ["sidebar is cluttered", "too much helper text"],
                "reference_output": "sidebar is cluttered. too much helper text.",
            },
            "evaluators": [{"kind": "llm-points", "params": {"mode": "recall"}}],
        },
        {
            "name": "accepted-after",
            "prompt": "review B",
            "metadata": {
                "split": "in_reference",
                "expected_points": ["sidebar is cluttered"],
                "reference_output": "",
            },
            "evaluators": [{"kind": "llm-points", "params": {"mode": "absent"}}],
            "pass_threshold": 1.0,
        },
    ]
}


@pytest.fixture
def cases_file(tmp_path: Path) -> Path:
    p = tmp_path / "cases.yaml"
    p.write_text(yaml.safe_dump(CASES))
    return p


@pytest.fixture(autouse=True)
def keyword_matcher(monkeypatch):
    """Covered when the point's first word appears in the text."""

    def match(text: str, pts: list[str]) -> list[bool]:
        return [p.split()[0] in text.lower() for p in pts]

    monkeypatch.setattr(points_mod, "DEFAULT_MATCHER", match)


def test_oracle_mode_scores_reference_output_and_passes(cases_file, tmp_path):
    report = run_suite(cases_file, reports_dir=tmp_path / "r", mode="oracle")
    assert report.overall_pass
    assert [c.score for c in report.cases] == [1.0, 1.0]


def test_null_mode_must_fail_recall_cases(cases_file, tmp_path):
    report = run_suite(cases_file, reports_dir=tmp_path / "r", mode="null", case_filter="finds")
    assert report.n_passed == 0
    assert report.overall_pass  # in null mode, passing means every case failed


def test_null_mode_flags_a_case_that_passes_on_nothing(cases_file, tmp_path):
    # An 'absent' case passes on empty output, so a null run over it is not clean.
    report = run_suite(cases_file, reports_dir=tmp_path / "r", mode="null")
    assert not report.overall_pass


def test_runtime_output_scored_grouped_and_stored(cases_file, tmp_path):
    calls: list[str] = []

    def runtime(prompt, case):
        calls.append(case.name)
        return "the sidebar is busy" if case.name == "finds-both" else "nothing to flag"

    out = tmp_path / "outputs"
    report = run_suite(
        cases_file, reports_dir=tmp_path / "r", runtime=runtime, group_by="split", outputs_dir=out
    )
    by = {c.case: c for c in report.cases}
    assert by["finds-both"].score == 0.5  # sidebar yes, helper text no
    assert by["accepted-after"].score == 1.0
    assert {g.group: g.n_cases for g in report.groups} == {"heldout": 1, "in_reference": 1}
    assert (out / "finds-both.run0.txt").read_text() == "the sidebar is busy"
    saved = json.loads((tmp_path / "r" / "latest.json").read_text())
    assert saved["groups"] and saved["mode"] == "normal"
    assert calls == ["finds-both", "accepted-after"]


def test_reuse_outputs_rescores_without_runtime_and_refuses_missing(cases_file, tmp_path):
    out = tmp_path / "outputs"
    out.mkdir()
    (out / "finds-both.run0.txt").write_text("too much text and a cluttered sidebar")

    def boom(prompt, case):
        raise AssertionError("runtime must not run when reusing outputs")

    report = run_suite(
        cases_file,
        reports_dir=tmp_path / "r",
        runtime=boom,
        outputs_dir=out,
        reuse_outputs=True,
        case_filter="finds",
    )
    assert report.cases[0].score == 1.0
    with pytest.raises(FileNotFoundError):
        run_suite(cases_file, reports_dir=tmp_path / "r", outputs_dir=out, reuse_outputs=True)


def test_repeat_keeps_each_run_score(cases_file, tmp_path):
    answers = iter(["sidebar", "sidebar too"])
    report = run_suite(
        cases_file,
        reports_dir=tmp_path / "r",
        runtime=lambda p, c: next(answers),
        repeat=2,
        case_filter="finds",
    )
    case = report.cases[0]
    assert case.run_scores == [0.5, 1.0]
    assert case.score == 0.75


def test_llm_points_verbatim_needs_no_matcher(monkeypatch):
    from aeval.evaluators import EvalContext

    def never(text, pts):
        raise AssertionError("verbatim points must not reach the matcher")

    monkeypatch.setattr(points_mod, "DEFAULT_MATCHER", never)
    ctx = EvalContext(
        case_name="c",
        prompt="",
        output="Fix: Sidebar  is cluttered.",
        metadata={"expected_points": ["sidebar is cluttered"]},
    )
    assert points_mod.llm_points(ctx).score == 1.0


def test_llm_points_matcher_error_is_a_zero_with_reason(monkeypatch):
    from aeval.evaluators import EvalContext

    def broken(text, pts):
        raise ValueError("bad reply")

    monkeypatch.setattr(points_mod, "DEFAULT_MATCHER", broken)
    ctx = EvalContext(
        case_name="c",
        prompt="",
        output="something else",
        metadata={"expected_points": ["sidebar is cluttered"]},
    )
    res = points_mod.llm_points(ctx)
    assert res.score == 0.0 and "matcher failed" in res.reason


def test_claude_matcher_retries_then_falls_back_to_another_model():
    calls: list[str | None] = []

    def ask(prompt, model):
        calls.append(model)
        if model == "sonnet":
            raise RuntimeError("safeguards flagged this message")
        return '{"reasoning": "x", "covered": [true, false], "confidence": "high"}'

    got = points_mod.claude_matcher("text", ["a", "b"], model="sonnet", ask=ask)
    assert got == [True, False]
    assert calls == ["sonnet", "sonnet", "opus"]


def test_claude_matcher_reports_every_failure():
    def ask(prompt, model):
        return "no json here"

    with pytest.raises(RuntimeError, match="all matcher attempts failed.*no JSON"):
        points_mod.claude_matcher("text", ["a"], model="sonnet", ask=ask)
