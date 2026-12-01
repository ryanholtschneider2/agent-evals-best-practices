"""`aeval` CLI.

Subcommands:
- `aeval grade --spec <path> --target <path> [--project <name>]`
- `aeval run --cases <path> [--runtime mod:fn] [--mode oracle|null] [--group-by key]`
- `aeval --version`
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from aeval import __version__


def _cmd_grade(args: argparse.Namespace) -> int:
    from aeval.runner import grade_project

    project = args.project or args.target.parent.name

    verdict = asyncio.run(
        grade_project(
            project=project,
            spec_path=args.spec,
            target_path=args.target,
            max_turns=args.max_turns,
        )
    )

    for line in verdict.get("pass_lines", []):
        print(line)
    for line in verdict.get("fail_lines", []):
        print(line)

    if args.json:
        out = {k: v for k, v in verdict.items() if k != "dataset_report"}
        print(json.dumps(out, indent=2), file=sys.stderr)
    return 0


def _load_attr(spec: str):
    """`package.module:attr` -> the attribute."""
    import importlib

    module, _, attr = spec.partition(":")
    if not attr:
        raise SystemExit(f"expected module:attr, got {spec!r}")
    return getattr(importlib.import_module(module), attr)


def _cmd_run(args: argparse.Namespace) -> int:
    import importlib

    from aeval.runner import run_suite

    for extra in args.path or []:
        sys.path.insert(0, str(extra))
    # Plugins register project evaluators into aeval.evaluators.REGISTRY on import.
    for plugin in args.plugin or []:
        importlib.import_module(plugin)
    runtime = _load_attr(args.runtime) if args.runtime else None

    report = run_suite(
        cases_path=args.cases,
        rubrics_path=args.rubrics,
        tier=args.tier,
        case_filter=args.case,
        reports_dir=args.reports_dir,
        suite_name=args.suite or "aeval-suite",
        runtime=runtime,
        mode=args.mode,
        group_by=args.group_by,
        repeat=args.repeat,
        outputs_dir=args.outputs_dir,
        reuse_outputs=args.reuse_outputs,
    )
    print(
        f"{report.suite} [{report.mode}]: {report.n_passed}/{report.n_cases} passed "
        f"({'PASS' if report.overall_pass else 'FAIL'}); "
        f"reports in {args.reports_dir}/"
    )
    for g in report.groups:
        print(
            f"  {report.group_by}={g.group}: {g.n_passed}/{g.n_cases} passed, mean {g.mean_score:.2f}"
        )
    return 0 if report.overall_pass else 1


def main() -> None:
    parser = argparse.ArgumentParser(prog="aeval", description="Agent evals base CLI.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_grade = sub.add_parser("grade", help="One-call LLM judge: spec + target → verdict.")
    p_grade.add_argument("--spec", required=True, type=Path)
    p_grade.add_argument("--target", required=True, type=Path)
    p_grade.add_argument(
        "--project",
        help="Logfire marker for this run (default: target's parent dir name).",
    )
    p_grade.add_argument("--max-turns", type=int, default=100)
    p_grade.add_argument("--json", action="store_true", help="Emit verdict JSON to stderr.")
    p_grade.set_defaults(func=_cmd_grade)

    p_run = sub.add_parser("run", help="Full YAML-driven suite.")
    p_run.add_argument("--cases", required=True, type=Path)
    p_run.add_argument("--rubrics", type=Path)
    p_run.add_argument("--tier", choices=["smoke", "regression", "full"])
    p_run.add_argument("--case", help="Run cases whose names start with this prefix.")
    p_run.add_argument("--reports-dir", default=Path("reports"), type=Path)
    p_run.add_argument("--suite", help="Logfire marker for the suite.")
    p_run.add_argument("--runtime", help="module:function, called as (prompt, case) -> output.")
    p_run.add_argument(
        "--plugin", action="append", help="Module to import first (registers evaluators)."
    )
    p_run.add_argument(
        "--path", action="append", help="Directory to add to sys.path for --runtime/--plugin."
    )
    p_run.add_argument(
        "--mode",
        choices=["normal", "oracle", "null"],
        default="normal",
        help="oracle: score each case's reference_output (must all pass). "
        "null: score an empty output (must all fail).",
    )
    p_run.add_argument("--group-by", help="Metadata key to summarize by, e.g. split.")
    p_run.add_argument(
        "--repeat", type=int, default=1, help="Runs per case; reports mean and each run."
    )
    p_run.add_argument("--outputs-dir", type=Path, help="Store each runtime output here.")
    p_run.add_argument(
        "--reuse-outputs",
        action="store_true",
        help="Rescore stored outputs from --outputs-dir without calling the runtime.",
    )
    p_run.set_defaults(func=_cmd_run)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
