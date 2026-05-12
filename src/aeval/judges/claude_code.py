"""Claude Code LLM judge.

Spawns a Claude Code agent via the Claude Agent SDK (OAuth via
`~/.claude/.credentials.json`) with Read+Bash+Grep+Glob tool access.
Reads a spec, exercises the target behaviorally, emits a JSON verdict
at the end of its response.

Two consumption shapes:

1. **Bare async function** — `grade(spec, target)` → verdict dict.
2. **`pydantic_evals.Evaluator`** — `ClaudeCodeJudge` for use in a
   `Dataset(evaluators=[...])` stack.

Same pattern as polymer-dev/data-agent's `ClaudeCodeJudge`.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic_evals.evaluators import Evaluator, EvaluatorContext

from aeval import telemetry

DEFAULT_SYSTEM_PROMPT = """You are a strict, behavioral grader for a software project.
Your job is to verify the implementation matches the spec — by RUNNING the
code, not by reading it. Source-grep is allowed for orientation only; a
capability only PASSes if you actually exercised it and observed the
spec'd behavior.

Stance:
- Be skeptical. Assume the agent who built this was overconfident.
- For ambiguous spec language, prefer the most useful interpretation.
- Capabilities the spec calls "bonus" / "optional" / "not required" do
  NOT count as gaps if missing.
- Source patterns (variable names, imports) are NEVER sufficient for a
  PASS. Only behavior counts.

Tools you can use:
- Read: read any file under the target dir or alongside it.
- Bash: install the project in a temp venv and run the binary / curl
  endpoints / inspect produced files. Free-form.
- Grep/Glob: orient yourself.

Setup hint (Python projects):
  cd <target>
  uv venv --quiet /tmp/grader-venv
  uv pip install --python /tmp/grader-venv/bin/python -e . --quiet
  <entry> --help

Don't modify any file in the target.

Output contract (STRICT — the parser is rigid):

For each capability you grade, emit one line to stdout:
  PASS: <one-line capability summary>
or:
  FAIL: <one-line capability summary>  (reason: <one-line reason>)

After all capability lines, emit a JSON verdict on its own line(s):
  ```json
  {
    "verdict": "PASS" or "FAIL",
    "score": 0.0-1.0,
    "n_pass": <int>,
    "n_fail": <int>,
    "capabilities": [
      {"name": "...", "status": "PASS"|"FAIL", "reason": "..."}
    ],
    "summary": "one-line overall note"
  }
  ```

Aim for 12-25 capability lines. Cover EVERY concrete capability the
spec mentions, including CLI flags, response fields, error codes,
ruff/test gates, README requirements.
"""


@dataclass
class GraderInput:
    """One grader run's input — what a `Case.inputs` holds."""

    project: str
    spec_path: Path
    target_path: Path


@dataclass
class GraderOutput:
    """One grader run's output — what the task fn returns."""

    verdict: dict[str, Any]


def parse_grader_output(text: str) -> dict[str, Any]:
    """Extract PASS/FAIL lines + JSON verdict from grader free-form text."""
    pass_lines: list[str] = []
    fail_lines: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("PASS:"):
            pass_lines.append(line)
        elif line.startswith("FAIL:"):
            fail_lines.append(line)

    verdict: dict[str, Any] | None = None
    candidates: list[str] = []
    fence_pattern = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
    candidates.extend(reversed(fence_pattern.findall(text)))
    if not candidates:
        depth = 0
        end = -1
        for i in range(len(text) - 1, -1, -1):
            ch = text[i]
            if ch == "}":
                if depth == 0:
                    end = i
                depth += 1
            elif ch == "{":
                depth -= 1
                if depth == 0 and end != -1:
                    candidates.append(text[i:end + 1])
                    break

    for cand in candidates:
        try:
            verdict = json.loads(cand)
            break
        except json.JSONDecodeError:
            continue

    if verdict is None:
        verdict = {
            "verdict": "FAIL" if fail_lines else "PASS",
            "score": 0.0,
            "n_pass": len(pass_lines),
            "n_fail": len(fail_lines),
            "capabilities": [],
            "summary": "no JSON verdict found in grader output",
            "error": "no_json",
        }
    else:
        verdict.setdefault("n_pass", len(pass_lines))
        verdict.setdefault("n_fail", len(fail_lines))
        if "verdict" not in verdict:
            verdict["verdict"] = "PASS" if not fail_lines else "FAIL"
        if "score" not in verdict:
            n = verdict["n_pass"] + verdict["n_fail"]
            verdict["score"] = verdict["n_pass"] / n if n else 0.0

    verdict["pass_lines"] = pass_lines
    verdict["fail_lines"] = fail_lines
    return verdict


async def grade(
    spec_path: Path | str,
    target_path: Path | str,
    *,
    max_turns: int = 100,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    extra_add_dirs: list[str] | None = None,
    project: str | None = None,
) -> dict[str, Any]:
    """Run a Claude Code grader against (spec, target).

    Returns a verdict dict (verdict, score, n_pass, n_fail, capabilities,
    summary, pass_lines, fail_lines). Auth: OAuth via
    `~/.claude/.credentials.json`. Strips `ANTHROPIC_API_KEY` so the
    CLI doesn't route through the API-key path.

    `project` is the Logfire marker on the span.
    """
    spec_path = Path(spec_path)
    target_path = Path(target_path)
    project_name = project or target_path.parent.name

    os.environ.pop("ANTHROPIC_API_KEY", None)

    try:
        from claude_agent_sdk import ClaudeAgentOptions, query
    except ImportError as exc:
        return _bootstrap_fail(
            "claude-agent-sdk not installed; install via "
            "`pip install 'aeval[claude]'` or `pip install claude-agent-sdk`",
            exc=str(exc),
        )

    if not spec_path.is_file():
        return _bootstrap_fail(f"spec not found at {spec_path}")
    if not target_path.is_dir():
        return _bootstrap_fail(f"target dir not found at {target_path}")

    spec_text = spec_path.read_text()
    user_prompt = (
        f"# Spec (verbatim)\n\n{spec_text}\n\n"
        f"# Target\n\n`{target_path}`\n\n"
        "Grade the implementation against the spec. Emit one PASS:/FAIL: line "
        "per capability, then the JSON verdict block. Begin."
    )

    add_dirs = [str(spec_path.parent), str(target_path.parent)]
    if extra_add_dirs:
        add_dirs.extend(extra_add_dirs)

    options = ClaudeAgentOptions(
        max_turns=max_turns,
        system_prompt=system_prompt,
        cwd=str(target_path),
        allowed_tools=["Read", "Bash", "Grep", "Glob"],
        permission_mode="bypassPermissions",
        add_dirs=add_dirs,
    )

    result_text = ""
    last_assistant_text = ""

    with telemetry.span(
        "aeval.claude_code.grade",
        project=project_name,
        spec_path=str(spec_path),
        target_path=str(target_path),
        max_turns=max_turns,
    ):
        try:
            async for message in query(prompt=user_prompt, options=options):
                if hasattr(message, "result") and message.result:
                    result_text = (
                        message.result if isinstance(message.result, str)
                        else str(message.result)
                    )
                content = getattr(message, "content", None)
                if content and isinstance(content, list):
                    for block in content:
                        text = getattr(block, "text", None)
                        if text:
                            last_assistant_text = text
        except Exception as exc:  # noqa: BLE001
            return _bootstrap_fail(f"SDK call raised: {exc}")

    final = result_text or last_assistant_text
    if not final:
        return _bootstrap_fail("grader produced no output")

    verdict = parse_grader_output(final)
    verdict["project"] = project_name
    return verdict


def grade_sync(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Sync wrapper around `grade()` for shell/CLI consumers."""
    return asyncio.run(grade(*args, **kwargs))


def _bootstrap_fail(reason: str, exc: str | None = None) -> dict[str, Any]:
    return {
        "verdict": "FAIL",
        "score": 0.0,
        "n_pass": 0,
        "n_fail": 1,
        "capabilities": [],
        "summary": reason,
        "error": "bootstrap" if exc is None else exc,
        "pass_lines": [],
        "fail_lines": [f"FAIL: grader bootstrap  (reason: {reason})"],
    }


# ─── pydantic_evals.Evaluator adapter ───


class ClaudeCodeJudge(Evaluator[GraderInput, GraderOutput]):
    """Pydantic-Evals Evaluator wrapper for the Claude Code grader.

    Drop into a `Dataset(evaluators=[...])`. Score is the verdict's
    aggregate score (0.0–1.0); pair with the Evaluator's threshold or
    Dataset.evaluators_threshold to convert to pass/fail.
    """

    async def evaluate(self, ctx: EvaluatorContext[GraderInput, GraderOutput]) -> float:
        return float(ctx.output.verdict.get("score", 0.0))


class ClaudeCodeJudgeBreakdown(Evaluator[GraderInput, GraderOutput]):
    """Per-capability variant: returns a dict of bool scores so the
    report shows one row per capability the grader produced."""

    async def evaluate(
        self, ctx: EvaluatorContext[GraderInput, GraderOutput]
    ) -> dict[str, bool]:
        caps = ctx.output.verdict.get("capabilities") or []
        return {
            cap.get("name", f"cap-{i}"): cap.get("status") == "PASS"
            for i, cap in enumerate(caps)
        }
