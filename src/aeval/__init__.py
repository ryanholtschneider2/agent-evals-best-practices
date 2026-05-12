"""aeval — agent-evals-best-practices base package.

Two consumption shapes:

1. **One-call grader** — quickest path. Spawn a Claude Code agent that
   reads a spec, exercises an implementation, and emits a verdict:

   ```python
   from aeval.judges.claude_code import grade

   verdict = await grade(spec_path, target_path)
   print(verdict["score"])  # 0.0–1.0
   ```

2. **YAML case + Evaluator stack** — for teams that want per-case
   rubrics, tiers, and a mix of deterministic + LLM evaluators:

   ```python
   from aeval.runner import run_suite

   report = run_suite(cases_path="evals/cases/smoke.yaml")
   ```

See the README and `templates/` for the YAML shape.
"""

from aeval.schema import (
    CaseResult,
    CaseSpec,
    CasesFile,
    CriterionResult,
    EvalRunReport,
    RubricCriterion,
    RubricsFile,
)

__all__ = [
    "CaseResult",
    "CaseSpec",
    "CasesFile",
    "CriterionResult",
    "EvalRunReport",
    "RubricCriterion",
    "RubricsFile",
]

__version__ = "0.1.0"
