"""Suite runner — dispatches eval cases through `pydantic_evals.Dataset`.

Two flavors:

1. **`grade_project()`** — one project = one Case + one ClaudeCodeJudge.
   Returns the verdict dict + the Pydantic-Evals report payload.
2. **`run_suite()`** — YAML-driven multi-case suite. Loads
   `aeval.schema.CasesFile`, applies the case-specified evaluator stack,
   writes `reports/latest.{json,md}`.

Both wrap their work in a Logfire span. Logfire is a no-op when
`LOGFIRE_TOKEN` is unset.
"""

from __future__ import annotations

import datetime as dt
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic_evals import Case, Dataset

from aeval import telemetry
from aeval.judges.claude_code import (
    ClaudeCodeJudge,
    ClaudeCodeJudgeBreakdown,
    GraderInput,
    GraderOutput,
    grade,
)
from aeval.loaders import load_cases, load_rubrics
from aeval.schema import (
    CaseResult,
    CaseSpec,
    CriterionResult,
    EvalRunReport,
    GroupSummary,
    RubricsFile,
)


async def grade_project(
    *,
    project: str,
    spec_path: Path | str,
    target_path: Path | str,
    max_turns: int = 100,
) -> dict[str, Any]:
    """Wrap a single project's grade-against-spec call in a pydantic-evals
    Dataset (one case, two evaluators: score + per-capability breakdown).

    Returns the raw verdict dict plus a `dataset_report` field with the
    Pydantic-Evals `EvaluationReport` payload.
    """
    telemetry.configure(service_name="aeval", project=project)

    grader_input = GraderInput(
        project=project,
        spec_path=Path(spec_path),
        target_path=Path(target_path),
    )

    async def _grade_task(inp: GraderInput) -> GraderOutput:
        verdict = await grade(
            spec_path=inp.spec_path,
            target_path=inp.target_path,
            max_turns=max_turns,
            project=inp.project,
        )
        return GraderOutput(verdict=verdict)

    dataset: Dataset[GraderInput, GraderOutput, Any] = Dataset(
        name=f"aeval-grade-{project}",
        cases=[Case(name=project, inputs=grader_input)],
        evaluators=[ClaudeCodeJudge(), ClaudeCodeJudgeBreakdown()],
    )

    with telemetry.span("aeval.grade_project", project=project):
        report = await dataset.evaluate(_grade_task)

    case_result = report.cases[0]
    verdict = case_result.output.verdict
    try:
        verdict["dataset_report"] = json.loads(report.model_dump_json())
    except Exception:  # noqa: BLE001
        verdict["dataset_report"] = {"error": "report serialisation failed"}
    return verdict


Runtime = Callable[[str, CaseSpec], str]
"""`(prompt, case) -> output`. Drives the agent or skill under test."""

MODES = ("normal", "oracle", "null")


def run_suite(
    cases_path: Path | str,
    *,
    rubrics_path: Path | str | None = None,
    reports_dir: Path | str = "reports",
    suite_name: str = "aeval-suite",
    tier: str | None = None,
    case_filter: str | None = None,
    runtime: Runtime | None = None,
    mode: str = "normal",
    group_by: str | None = None,
    repeat: int = 1,
    outputs_dir: Path | str | None = None,
    reuse_outputs: bool = False,
) -> EvalRunReport:
    """Load a YAML cases file, produce each case's output, score it, write reports.

    Output per case comes from, in order: the reference answer (`mode="oracle"`),
    an empty string (`mode="null"`), a cached output (`reuse_outputs`), the
    `runtime`, or the case's `metadata.output`.

    The two check modes test the scorer, not the agent. `oracle` feeds each
    case its `metadata.reference_output`; a scorer that does not pass every
    case on its own reference is broken. `null` feeds an empty output; a case
    that still passes measures nothing. In `null` mode `overall_pass` means
    every case failed.

    `group_by` names a metadata key (for example `split`) and adds one
    summary per value, so a held-out split is reported apart from the rest.
    `repeat` runs each case several times; `score` is the mean and
    `run_scores` keeps each run, so run-to-run noise is visible.
    `outputs_dir` stores each runtime output; `reuse_outputs` rescores those
    stored outputs without calling the runtime again.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
    if repeat < 1:
        raise ValueError("repeat must be >= 1")
    cases_file = load_cases(cases_path)
    rubrics = load_rubrics(rubrics_path) if rubrics_path else RubricsFile()
    out_cache = Path(outputs_dir) if outputs_dir else None
    if out_cache:
        out_cache.mkdir(parents=True, exist_ok=True)

    telemetry.configure(service_name="aeval", project=suite_name)

    cases = list(cases_file.cases)
    if tier:
        cases = [c for c in cases if c.tier == tier]
    if case_filter:
        cases = [c for c in cases if c.name.startswith(case_filter)]

    started = dt.datetime.now(dt.timezone.utc)
    results: list[CaseResult] = []

    with telemetry.span("aeval.run_suite", suite=suite_name, n_cases=len(cases), mode=mode):
        for case in cases:
            runs: list[CaseResult] = []
            for i in range(repeat):
                t0 = time.monotonic()
                output = _case_output(case, i, mode, runtime, out_cache, reuse_outputs)
                res = _evaluate_yaml_case(case, rubrics, output)
                res.elapsed_seconds = time.monotonic() - t0
                runs.append(res)
            results.append(_merge_runs(case, runs, rubrics, group_by))

    finished = dt.datetime.now(dt.timezone.utc)
    n_passed = sum(1 for r in results if r.pass_)
    if mode == "null":
        overall = bool(results) and n_passed == 0
    else:
        overall = bool(results) and n_passed == len(results)
    report = EvalRunReport(
        suite=suite_name,
        tier=tier,
        case_filter=case_filter,
        judge_model=rubrics.judge_model,
        pass_threshold=rubrics.pass_threshold,
        n_cases=len(results),
        n_passed=n_passed,
        overall_pass=overall,
        cases=results,
        started_at=started.isoformat(timespec="seconds"),
        finished_at=finished.isoformat(timespec="seconds"),
        mode=mode,
        group_by=group_by,
        groups=_group_summaries(results) if group_by else [],
    )

    out = Path(reports_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "latest.json").write_text(
        json.dumps(report.model_dump(by_alias=True, mode="json"), indent=2),
        encoding="utf-8",
    )
    (out / "latest.md").write_text(_render_markdown(report), encoding="utf-8")
    return report


def _case_output(
    case: CaseSpec,
    run_index: int,
    mode: str,
    runtime: Runtime | None,
    out_cache: Path | None,
    reuse_outputs: bool,
) -> str:
    match mode:
        case "oracle":
            ref = case.metadata.get("reference_output", "")
            return ref if isinstance(ref, str) else json.dumps(ref)
        case "null":
            return ""
    cache_file = out_cache / f"{case.name}.run{run_index}.txt" if out_cache else None
    if reuse_outputs:
        if cache_file is None or not cache_file.exists():
            # A rescore that silently falls back to a live run is no longer a
            # rescore of the frozen outputs, so refuse instead.
            raise FileNotFoundError(f"no stored output for {case.name} run {run_index}")
        return cache_file.read_text(encoding="utf-8")
    if runtime is None:
        return case.metadata.get("output", "")
    output = runtime(case.prompt, case)
    if cache_file is not None:
        cache_file.write_text(output, encoding="utf-8")
    return output


def _merge_runs(
    case: CaseSpec, runs: list[CaseResult], rubrics: RubricsFile, group_by: str | None
) -> CaseResult:
    first = runs[0]
    scores = [r.score for r in runs]
    mean = sum(scores) / len(scores)
    threshold = case.pass_threshold if case.pass_threshold is not None else rubrics.pass_threshold
    group = str(case.metadata.get(group_by, "none")) if group_by else None
    return first.model_copy(
        update={
            "score": mean,
            "pass_": mean >= threshold,
            "run_scores": scores,
            "elapsed_seconds": sum(r.elapsed_seconds for r in runs),
            "group": group,
        }
    )


def _group_summaries(results: list[CaseResult]) -> list[GroupSummary]:
    by: dict[str, list[CaseResult]] = {}
    for r in results:
        by.setdefault(r.group or "none", []).append(r)
    return [
        GroupSummary(
            group=g,
            n_cases=len(rs),
            n_passed=sum(1 for r in rs if r.pass_),
            mean_score=sum(r.score for r in rs) / len(rs),
        )
        for g, rs in sorted(by.items())
    ]


def _evaluate_yaml_case(case, rubrics: RubricsFile, output: str | None = None) -> CaseResult:
    from aeval.evaluators import EvalContext, resolve
    from aeval.schema import EvaluatorSpec

    ctx = EvalContext(
        case_name=case.name,
        prompt=case.prompt,
        output=case.metadata.get("output", "") if output is None else output,
        target_path=(
            Path(case.metadata["target_path"]) if "target_path" in case.metadata else None
        ),
        metadata=case.metadata,
    )

    eval_specs = [_to_eval_spec(e) for e in case.evaluators] or [
        EvaluatorSpec(kind=c.name) for c in rubrics.criteria
    ]

    crits: list[CriterionResult] = []
    for spec in eval_specs:
        try:
            fn = resolve(spec.kind)
        except KeyError as exc:
            crits.append(CriterionResult(criterion=spec.kind, score=0.0, reason=str(exc)))
            continue
        try:
            crits.append(fn(ctx, **spec.params))
        except Exception as exc:  # noqa: BLE001
            crits.append(
                CriterionResult(
                    criterion=spec.kind, score=0.0, reason=f"evaluator raised: {exc}"
                )
            )

    score = sum(c.score for c in crits) / len(crits) if crits else 0.0
    threshold = (
        case.pass_threshold if case.pass_threshold is not None else rubrics.pass_threshold
    )

    return CaseResult(
        case=case.name,
        tier=case.tier,
        score=score,
        pass_=score >= threshold,
        criteria=crits,
        output=ctx.output,
        elapsed_seconds=0.0,
    )


def _to_eval_spec(item):
    from aeval.schema import EvaluatorSpec
    if isinstance(item, EvaluatorSpec):
        return item
    return EvaluatorSpec(kind=item)


def _render_markdown(report: EvalRunReport) -> str:
    lines = [
        f"# {report.suite}",
        "",
        f"- **{report.n_passed}/{report.n_cases} passed**  "
        f"({'PASS' if report.overall_pass else 'FAIL'})",
        f"- Judge: `{report.judge_model}`  |  threshold: {report.pass_threshold}",
        f"- Tier: `{report.tier or 'all'}`  |  filter: `{report.case_filter or '—'}`",
        f"- {report.started_at} → {report.finished_at}",
        f"- Mode: `{report.mode}`",
        "",
    ]
    if report.groups:
        lines += [f"## By `{report.group_by}`", "", "| group | passed | mean score |", "|---|---|---|"]
        lines += [f"| {g.group} | {g.n_passed}/{g.n_cases} | {g.mean_score:.2f} |" for g in report.groups]
        lines.append("")
    lines += [
        "## Cases",
        "",
    ]
    for c in report.cases:
        glyph = "✅" if c.pass_ else "❌"
        lines.append(f"### {glyph} {c.case}  ({c.score:.2f}, {c.elapsed_seconds:.1f}s)")
        if len(c.run_scores) > 1:
            lines.append(f"- runs: {', '.join(f'{x:.2f}' for x in c.run_scores)}")
        for cr in c.criteria:
            cr_glyph = "✓" if cr.score >= 0.5 else "✗"
            lines.append(f"- {cr_glyph} **{cr.criterion}** — {cr.score:.2f} — {cr.reason}")
        lines.append("")
    return "\n".join(lines) + "\n"
