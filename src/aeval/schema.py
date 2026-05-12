"""Pydantic schema for case files, rubrics, and run reports.

Originally drafted in `templates/schema.py` as a copy-paste starter; now
load-bearing — `aeval.loaders` and `aeval.runner` import from here at runtime.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Tier = Literal["smoke", "regression", "full"]
RunMode = Literal["single_step", "full_turn", "multi_turn_sim", "environment_task"]


class EvaluatorSpec(BaseModel):
    """Reference to an evaluator + its parameters. Resolved against
    aeval's registry (see `aeval.evaluators.REGISTRY`) at runtime."""

    kind: str
    params: dict[str, Any] = Field(default_factory=dict)


class CaseSpec(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    prompt: str
    tier: Tier = "smoke"
    run_mode: RunMode = "full_turn"
    environment: str | None = None
    user_sim: str | None = None
    max_turns: int | None = None
    expected_tools: list[str] = Field(default_factory=list)
    setup_prompts: list[str] = Field(default_factory=list)
    evaluators: list[str | EvaluatorSpec] = Field(default_factory=list)
    per_turn_evaluators: list[str | EvaluatorSpec] = Field(default_factory=list)
    final_evaluators: list[str | EvaluatorSpec] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    pass_threshold: float | None = None


class CasesFile(BaseModel):
    cases: list[CaseSpec]


class RubricCriterion(BaseModel):
    name: str
    rubric: str
    scoring_guide: str = ""


class RubricsFile(BaseModel):
    judge_model: str = "claude:sonnet"
    pass_threshold: float = 0.75
    criteria: list[RubricCriterion] = Field(default_factory=list)


class CriterionResult(BaseModel):
    criterion: str
    score: float
    reason: str = ""


class CaseResult(BaseModel):
    """`pass_` aliases as `pass` for the JSON report."""

    model_config = ConfigDict(populate_by_name=True)

    case: str
    tier: Tier
    score: float
    pass_: bool = Field(alias="pass")
    criteria: list[CriterionResult] = Field(default_factory=list)
    output: str = ""
    trace: dict[str, Any] = Field(default_factory=dict)
    elapsed_seconds: float = 0.0


class EvalRunReport(BaseModel):
    suite: str
    tier: Tier | None = None
    case_filter: str | None = None
    judge_model: str
    pass_threshold: float
    n_cases: int
    n_passed: int
    overall_pass: bool
    cases: list[CaseResult]
    started_at: str
    finished_at: str
