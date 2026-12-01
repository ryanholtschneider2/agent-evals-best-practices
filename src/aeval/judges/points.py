"""`llm-points`: did the output raise each expected point?

Many judged evals reduce to a list of points a good answer must make (a
reviewer's findings, a diagnosis, a set of facts) or must not make (issues an
accepted version no longer has). This evaluator scores coverage of such a list.

- `mode: recall` (default) scores covered / total. Use it for "the answer
  should say these things".
- `mode: absent` scores 1 - covered / total. Use it for "the answer should no
  longer flag these things", which is how a false alarm on an accepted
  version shows up.

A point the output contains verbatim (case and whitespace folded) counts as
covered without a model call, so an identity control (`aeval run --mode
oracle` with the points restated as the reference output) is deterministic
and must score 1.0. Everything else goes to a matcher: by default a one-turn
Claude call through the Agent SDK over OAuth, with no tools.

YAML:

    evaluators:
      - kind: llm-points
        params: {points_key: expected_points, mode: recall}
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import Callable
from typing import Any

from aeval.schema import CriterionResult

Matcher = Callable[[str, list[str]], list[bool]]

MATCH_PROMPT = """You decide whether a piece of text raises each listed point.

A point is raised when the text states the same problem or fact, in any
wording, specific enough that someone acting on the text would address it.
A vaguer neighbour does not count ("could be cleaner" does not raise "remove
the footer tagline"). Do not reward the text for points it only hints at.

Return only JSON, reasoning first:
{{"reasoning": "...", "covered": [true or false, one per point, in order], "confidence": "low|medium|high"}}

POINTS:
{points}

TEXT:
{text}
"""


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _ask_claude(prompt: str, model: str | None) -> str:
    """One turn, no tools. With tools available the model sometimes tries to
    open files the text mentions and the call ends on the turn limit or a
    safeguard refusal instead of an answer."""
    from claude_agent_sdk import ClaudeAgentOptions, query

    opts: dict[str, Any] = {"max_turns": 1, "tools": []}
    if model:
        opts["model"] = model
    options = ClaudeAgentOptions(**opts)

    async def _run() -> str:
        final = ""
        async for message in query(prompt=prompt, options=options):
            result = getattr(message, "result", None)
            if result:
                final = result if isinstance(result, str) else str(result)
            for block in getattr(message, "content", None) or []:
                if getattr(block, "text", None):
                    final = final or block.text
        return final

    return asyncio.run(_run())


def _parse_covered(reply: str, n: int) -> list[bool]:
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    if not match:
        raise ValueError("matcher reply had no JSON")
    covered = json.loads(match.group(0)).get("covered")
    if not isinstance(covered, list) or len(covered) != n:
        raise ValueError(f"matcher returned {covered!r} for {n} points")
    return [bool(c) for c in covered]


# Tried in order after the requested model; a transient refusal or bad reply
# on one model should not turn into a zero score.
FALLBACK_MODELS: tuple[str, ...] = ("opus",)
ATTEMPTS_PER_MODEL = 2


def claude_matcher(
    text: str,
    points: list[str],
    model: str | None = None,
    ask: Callable[[str, str | None], str] | None = None,
) -> list[bool]:
    """Claude Code over OAuth, no tools. Retries, then falls back to another
    model; raises with every error seen so the criterion records why."""
    os.environ.pop("ANTHROPIC_API_KEY", None)
    ask = ask or _ask_claude
    numbered = "\n".join(f"{i + 1}. {p}" for i, p in enumerate(points))
    prompt = MATCH_PROMPT.format(points=numbered, text=text[:60000])
    errors: list[str] = []
    for m in [model, *[f for f in FALLBACK_MODELS if f != model]]:
        for _ in range(ATTEMPTS_PER_MODEL):
            try:
                return _parse_covered(ask(prompt, m), len(points))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{m or 'default'}: {str(exc)[:160]}")
    raise RuntimeError("all matcher attempts failed: " + " | ".join(errors))


# Swappable for tests and for other providers.
DEFAULT_MATCHER: Matcher = claude_matcher


def llm_points(
    ctx: Any,
    points_key: str = "expected_points",
    mode: str = "recall",
    model: str | None = None,
    **_: Any,
) -> CriterionResult:
    name = f"llm-points:{mode}"
    points = ctx.metadata.get(points_key) or []
    if not isinstance(points, list) or not all(isinstance(p, str) for p in points):
        return CriterionResult(
            criterion=name, score=0.0, reason=f"metadata.{points_key} is not a list of strings"
        )
    if not points:
        return CriterionResult(criterion=name, score=1.0, reason="no points listed")

    text = ctx.output or ""
    if not text.strip():
        covered = [False] * len(points)
    else:
        folded = _norm(text)
        covered = [_norm(p) in folded for p in points]
        rest = [i for i, c in enumerate(covered) if not c]
        if rest:
            matcher = DEFAULT_MATCHER
            try:
                judged = (
                    matcher(text, [points[i] for i in rest], model)  # type: ignore[call-arg]
                    if matcher is claude_matcher
                    else matcher(text, [points[i] for i in rest])
                )
            except Exception as exc:  # noqa: BLE001
                return CriterionResult(criterion=name, score=0.0, reason=f"matcher failed: {exc}")
            for i, c in zip(rest, judged, strict=True):
                covered[i] = c

    n_cov = sum(covered)
    missed = [p for p, c in zip(points, covered, strict=True) if not c]
    hit = [p for p, c in zip(points, covered, strict=True) if c]
    match mode:
        case "recall":
            score = n_cov / len(points)
            reason = f"{n_cov}/{len(points)} raised" + (f"; missed: {missed}" if missed else "")
        case "absent":
            score = 1 - n_cov / len(points)
            reason = f"{n_cov}/{len(points)} still raised" + (f": {hit}" if hit else "")
        case other:
            return CriterionResult(criterion=name, score=0.0, reason=f"unknown mode {other!r}")
    return CriterionResult(criterion=name, score=score, reason=reason)
