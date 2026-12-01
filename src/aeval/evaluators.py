"""Deterministic evaluators + the resolver registry.

Each evaluator is a callable that takes an `EvalContext` (case + output +
target_path) and returns a `CriterionResult`. The registry maps `kind:` strings
(used in YAML case files) to constructors.

LLM judges live in `aeval.judges.*`. They're registered here lazily so that
importing this module doesn't require `claude-agent-sdk`.

Add new deterministic evaluators by writing a function with this signature:

    def my_check(ctx: EvalContext, **params: Any) -> CriterionResult: ...

then register it:

    REGISTRY["my-check"] = my_check
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from aeval.schema import CriterionResult


@dataclass
class EvalContext:
    """What an evaluator receives.

    `output` is the agent's stdout / final-message text for response-shape
    checks. `target_path` is the project under test (for file existence /
    artifact checks). `metadata` is the case's `metadata:` block from YAML.
    """

    case_name: str
    prompt: str
    output: str = ""
    target_path: Path | None = None
    metadata: dict[str, Any] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.metadata is None:
            self.metadata = {}


# ─────────── deterministic evaluators ───────────


def file_exists(ctx: EvalContext, path: str = "", **_: Any) -> CriterionResult:
    """Score 1.0 if `<target_path>/<path>` exists."""
    if ctx.target_path is None:
        return CriterionResult(criterion="file-exists", score=0.0, reason="no target_path supplied")
    target = ctx.target_path / path
    ok = target.exists()
    return CriterionResult(
        criterion=f"file-exists:{path}",
        score=1.0 if ok else 0.0,
        reason=f"{target} {'exists' if ok else 'missing'}",
    )


def contains_keyword(ctx: EvalContext, keyword: str = "", case_sensitive: bool = False, **_: Any) -> CriterionResult:
    """Score 1.0 if `keyword` appears in `ctx.output`."""
    hay = ctx.output if case_sensitive else ctx.output.lower()
    needle = keyword if case_sensitive else keyword.lower()
    ok = needle in hay
    return CriterionResult(
        criterion=f"contains:{keyword}",
        score=1.0 if ok else 0.0,
        reason=f"keyword {'found' if ok else 'absent'}",
    )


def matches_regex(ctx: EvalContext, pattern: str = "", **_: Any) -> CriterionResult:
    """Score 1.0 if the regex matches `ctx.output`."""
    try:
        ok = bool(re.search(pattern, ctx.output, re.MULTILINE))
    except re.error as exc:
        return CriterionResult(
            criterion=f"regex:{pattern}",
            score=0.0,
            reason=f"invalid regex: {exc}",
        )
    return CriterionResult(
        criterion=f"regex:{pattern}",
        score=1.0 if ok else 0.0,
        reason=f"pattern {'matched' if ok else 'unmatched'}",
    )


def json_shape(ctx: EvalContext, required_keys: list[str] | None = None, **_: Any) -> CriterionResult:
    """Score 1.0 if `ctx.output` parses as JSON and contains all `required_keys`."""
    required = required_keys or []
    try:
        data = json.loads(ctx.output)
    except json.JSONDecodeError as exc:
        return CriterionResult(criterion="json-shape", score=0.0, reason=f"not JSON: {exc}")
    if not isinstance(data, dict):
        return CriterionResult(
            criterion="json-shape",
            score=0.5 if required else 1.0,
            reason=f"parsed as {type(data).__name__}, not dict",
        )
    missing = [k for k in required if k not in data]
    if missing:
        return CriterionResult(
            criterion="json-shape",
            score=0.0,
            reason=f"missing keys: {missing}",
        )
    return CriterionResult(
        criterion="json-shape",
        score=1.0,
        reason=f"all {len(required)} required keys present",
    )


def responds_with_content(ctx: EvalContext, min_chars: int = 30, **_: Any) -> CriterionResult:
    """Did the agent produce a non-trivial response?"""
    n = len(ctx.output.strip())
    ok = n >= min_chars
    return CriterionResult(
        criterion="responds-with-content",
        score=1.0 if ok else (n / max(min_chars, 1)),
        reason=f"{n} chars (>= {min_chars} = pass)",
    )


# ─────────── registry ───────────

EvaluatorFn = Callable[..., CriterionResult]

REGISTRY: dict[str, EvaluatorFn] = {
    "file-exists": file_exists,
    "contains": contains_keyword,
    "regex": matches_regex,
    "json-shape": json_shape,
    "responds-with-content": responds_with_content,
}


def _llm_points(ctx: EvalContext, **params: Any) -> CriterionResult:
    # Imported on use so the deterministic evaluators need no LLM dependency.
    from aeval.judges.points import llm_points

    return llm_points(ctx, **params)


REGISTRY["llm-points"] = _llm_points


def resolve(kind: str) -> EvaluatorFn:
    """Look up an evaluator by `kind:` string. Raises KeyError on miss."""
    if kind not in REGISTRY:
        raise KeyError(
            f"unknown evaluator kind {kind!r}; registered: {sorted(REGISTRY)}"
        )
    return REGISTRY[kind]
