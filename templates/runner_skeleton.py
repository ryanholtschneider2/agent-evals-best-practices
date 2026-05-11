from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

import yaml

from schema import CaseResult, CasesFile, CriterionResult, EvalRunReport, RubricsFile


ROOT = Path(__file__).resolve().parent
CASES_DIR = ROOT / "cases"
RUBRICS_PATH = ROOT / "rubrics" / "shared.yaml"
REPORTS_DIR = ROOT / "reports"


def load_cases(tier: str | None) -> list:
    paths = [CASES_DIR / f"{tier}.yaml"] if tier else sorted(CASES_DIR.glob("*.yaml"))
    cases = []
    for path in paths:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        cases.extend(CasesFile.model_validate(data).cases)
    return cases


def load_rubrics() -> RubricsFile:
    data = yaml.safe_load(RUBRICS_PATH.read_text(encoding="utf-8")) or {}
    return RubricsFile.model_validate(data)


def run_agent(prompt: str) -> tuple[str, dict]:
    """Replace with the real agent driver.

    Return final text plus trace metadata such as tools called, sources read,
    files written, latency, model, and any safety/escalation events.
    """
    return f"stub response for: {prompt[:80]}", {"tools": [], "sources": []}


def score_case(case, rubrics: RubricsFile) -> CaseResult:
    output, trace = run_agent(case.prompt)
    criteria = case.evaluators or [criterion.name for criterion in rubrics.criteria]
    results = [
        CriterionResult(
            criterion=name,
            score=0.5,
            reason="stub score; replace with code evaluator or LLM judge",
        )
        for name in criteria
    ]
    score = sum(result.score for result in results) / len(results)
    threshold = case.pass_threshold or rubrics.pass_threshold
    return CaseResult(
        case=case.name,
        tier=case.tier,
        score=score,
        pass_=score >= threshold,
        criteria=results,
        output=output,
        trace=trace,
        elapsed_seconds=0.0,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tier", choices=["smoke", "regression", "full"])
    parser.add_argument("--case", help="Run cases whose names start with this prefix")
    args = parser.parse_args()

    started = dt.datetime.now(dt.UTC)
    rubrics = load_rubrics()
    cases = load_cases(args.tier)
    if args.case:
        cases = [case for case in cases if case.name.startswith(args.case)]

    results = [score_case(case, rubrics) for case in cases]
    finished = dt.datetime.now(dt.UTC)
    report = EvalRunReport(
        suite="agent-evals",
        tier=args.tier,
        case_filter=args.case,
        judge_model=rubrics.judge_model,
        pass_threshold=rubrics.pass_threshold,
        n_cases=len(results),
        n_passed=sum(1 for result in results if result.pass_),
        overall_pass=all(result.pass_ for result in results),
        cases=results,
        started_at=started.isoformat(),
        finished_at=finished.isoformat(),
    )

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    payload = report.model_dump(by_alias=True, mode="json")
    (REPORTS_DIR / "latest.json").write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
