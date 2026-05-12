"""`aebp` CLI — quick smoke and grade entry points.

Subcommands:

- `aebp grade --spec <path> --target <path>` — run the Claude Code judge
  against an implementation + spec, emit PASS:/FAIL: lines and a JSON
  verdict.
- `aebp run --cases <path> [--rubrics <path>] [--tier smoke]` — run a
  full YAML-driven suite (caller supplies the runtime via a `--runtime`
  module path; deterministic-only suites need no runtime).
- `aebp version` — print the version string.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from importlib import import_module
from pathlib import Path

from aebp import __version__


def _cmd_grade(args: argparse.Namespace) -> int:
    from aebp.judges.claude_code import grade

    verdict = asyncio.run(
        grade(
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
        print(json.dumps(verdict, indent=2), file=sys.stderr)
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    from aebp.runner import run_suite

    runtime = None
    if args.runtime:
        module_path, _, attr = args.runtime.partition(":")
        if not attr:
            print(f"--runtime must be 'module:callable'; got {args.runtime!r}", file=sys.stderr)
            return 2
        module = import_module(module_path)
        runtime = getattr(module, attr)

    report = run_suite(
        cases_path=args.cases,
        rubrics_path=args.rubrics,
        runtime=runtime,
        target_path=args.target,
        tier=args.tier,
        case_filter=args.case,
        reports_dir=args.reports_dir,
    )
    print(f"{report.suite}: {report.n_passed}/{report.n_cases} passed "
          f"({'PASS' if report.overall_pass else 'FAIL'}); "
          f"reports in {args.reports_dir}/")
    return 0 if report.overall_pass else 1


def main() -> None:
    parser = argparse.ArgumentParser(prog="aebp", description="Agent evals base CLI.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_grade = sub.add_parser(
        "grade",
        help="One-call LLM judge: spec + target → verdict.",
    )
    p_grade.add_argument("--spec", required=True, type=Path, help="Path to spec.md")
    p_grade.add_argument("--target", required=True, type=Path, help="Path to target/")
    p_grade.add_argument("--max-turns", type=int, default=30)
    p_grade.add_argument("--json", action="store_true", help="Emit verdict JSON to stderr")
    p_grade.set_defaults(func=_cmd_grade)

    p_run = sub.add_parser("run", help="Full YAML-driven suite.")
    p_run.add_argument("--cases", required=True, type=Path)
    p_run.add_argument("--rubrics", type=Path)
    p_run.add_argument("--target", type=Path, help="Pass to evaluators that need filesystem access.")
    p_run.add_argument("--runtime", help="Python path 'mod:callable' for agent invocation.")
    p_run.add_argument("--tier", choices=["smoke", "regression", "full"])
    p_run.add_argument("--case", help="Run cases whose names start with this prefix.")
    p_run.add_argument("--reports-dir", default="reports", type=Path)
    p_run.set_defaults(func=_cmd_run)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
