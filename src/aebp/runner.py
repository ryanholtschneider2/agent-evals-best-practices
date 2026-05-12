"""Suite runner — loads YAML cases, invokes a runtime, applies evaluators,
writes a report.

The runtime is caller-supplied: a callable `(prompt: str, case: CaseSpec) -> str`
that produces the agent's output for a given case. Deterministic-only suites
(no LLM in the loop) can pass `runtime=None` and rely on file-shape evaluators.

LLM judges are pulled from `aebp.judges.*` and wired in via the evaluator
registry — they show up as `kind: claude-code-judge` (or similar) in YAML.

This runner stays simple — no pydantic_evals coupling. Plug-in the data-agent
pattern (full Dataset/EvaluatorContext) if you want richer reporting.
"""

from __future__ import annotations

import datetime as dt
import json
import time
from pathlib import Path
from typing import Callable

from aebp.evaluators import EvalContext, resolve
from aebp.loaders import load_cases, load_rubrics
from aebp.schema import (
    CaseResult,
    CaseSpec,
    CriterionResult,
    EvalRunReport,
    EvaluatorSpec,
    RubricsFile,
)

Runtime = Callable[[str, CaseSpec], str]


def _to_eval_spec(item: str | EvaluatorSpec) -> EvaluatorSpec:
    if isinstance(item, EvaluatorSpec):
        return item
    return EvaluatorSpec(kind=item)


def evaluate_case(
    case: CaseSpec,
    rubrics: RubricsFile,
    runtime: Runtime | None,
    target_path: Path | None,
) -> CaseResult:
    """Run one case through the runtime, then score it with each evaluator."""
    started = time.monotonic()

    output = ""
    if runtime is not None:
        output = runtime(case.prompt, case)

    ctx = EvalContext(
        case_name=case.name,
        prompt=case.prompt,
        output=output,
        target_path=target_path,
        metadata=case.metadata,
    )

    eval_specs = [_to_eval_spec(e) for e in case.evaluators] or [
        EvaluatorSpec(kind=c.name) for c in rubrics.criteria
    ]

    results: list[CriterionResult] = []
    for spec in eval_specs:
        try:
            fn = resolve(spec.kind)
        except KeyError as exc:
            results.append(
                CriterionResult(
                    criterion=spec.kind,
                    score=0.0,
                    reason=str(exc),
                )
            )
            continue
        try:
            results.append(fn(ctx, **spec.params))
        except Exception as exc:  # noqa: BLE001
            results.append(
                CriterionResult(
                    criterion=spec.kind,
                    score=0.0,
                    reason=f"evaluator raised: {exc}",
                )
            )

    score = sum(r.score for r in results) / len(results) if results else 0.0
    threshold = case.pass_threshold if case.pass_threshold is not None else rubrics.pass_threshold

    return CaseResult(
        case=case.name,
        tier=case.tier,
        score=score,
        pass_=score >= threshold,
        criteria=results,
        output=output,
        elapsed_seconds=time.monotonic() - started,
    )


def run_suite(
    cases_path: Path | str,
    *,
    rubrics_path: Path | str | None = None,
    runtime: Runtime | None = None,
    target_path: Path | str | None = None,
    tier: str | None = None,
    case_filter: str | None = None,
    reports_dir: Path | str = "reports",
    suite_name: str = "aebp-suite",
) -> EvalRunReport:
    """Top-level entrypoint. Loads cases + rubrics, runs each case, writes
    `<reports_dir>/latest.{json,md}`, returns the structured report."""
    cases_path = Path(cases_path)
    cases_file = load_cases(cases_path)
    rubrics = (
        load_rubrics(rubrics_path)
        if rubrics_path
        else RubricsFile()
    )
    target = Path(target_path) if target_path else None

    cases = list(cases_file.cases)
    if tier:
        cases = [c for c in cases if c.tier == tier]
    if case_filter:
        cases = [c for c in cases if c.name.startswith(case_filter)]

    started = dt.datetime.now(dt.timezone.utc)
    results = [evaluate_case(c, rubrics, runtime, target) for c in cases]
    finished = dt.datetime.now(dt.timezone.utc)

    report = EvalRunReport(
        suite=suite_name,
        tier=tier,
        case_filter=case_filter,
        judge_model=rubrics.judge_model,
        pass_threshold=rubrics.pass_threshold,
        n_cases=len(results),
        n_passed=sum(1 for r in results if r.pass_),
        overall_pass=all(r.pass_ for r in results) if results else False,
        cases=results,
        started_at=started.isoformat(timespec="seconds"),
        finished_at=finished.isoformat(timespec="seconds"),
    )

    out = Path(reports_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "latest.json").write_text(
        json.dumps(report.model_dump(by_alias=True, mode="json"), indent=2),
        encoding="utf-8",
    )
    (out / "latest.md").write_text(_render_markdown(report), encoding="utf-8")
    return report


def _render_markdown(report: EvalRunReport) -> str:
    lines = [
        f"# {report.suite}",
        "",
        f"- **{report.n_passed}/{report.n_cases} passed**  ({'PASS' if report.overall_pass else 'FAIL'})",
        f"- Judge: `{report.judge_model}`  |  threshold: {report.pass_threshold}",
        f"- Tier: `{report.tier or 'all'}`  |  filter: `{report.case_filter or '—'}`",
        f"- {report.started_at} → {report.finished_at}",
        "",
        "## Cases",
        "",
    ]
    for c in report.cases:
        glyph = "✅" if c.pass_ else "❌"
        lines.append(f"### {glyph} {c.case}  ({c.score:.2f}, {c.elapsed_seconds:.1f}s)")
        for cr in c.criteria:
            cr_glyph = "✓" if cr.score >= 0.5 else "✗"
            lines.append(f"- {cr_glyph} **{cr.criterion}** — {cr.score:.2f} — {cr.reason}")
        lines.append("")
    return "\n".join(lines) + "\n"
