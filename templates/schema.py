from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


Tier = Literal["smoke", "regression", "full"]
RunMode = Literal["single_step", "full_turn", "multi_turn_sim", "environment_task"]


class EvaluatorSpec(BaseModel):
    kind: str
    params: dict[str, Any] = Field(default_factory=dict)


class CaseSpec(BaseModel):
    name: str
    prompt: str
    tier: Tier = "smoke"
    run_mode: RunMode = "full_turn"
    environment: str | None = None
    user_sim: str | None = None
    max_turns: int | None = None
    expected_tools: list[str] = Field(default_factory=list)
    setup_prompts: list[str] = Field(default_factory=list)
    evaluators: list[str] = Field(default_factory=list)
    per_turn_evaluators: list[str] = Field(default_factory=list)
    final_evaluators: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    pass_threshold: float | None = None


class CasesFile(BaseModel):
    cases: list[CaseSpec]


class RubricCriterion(BaseModel):
    name: str
    rubric: str
    scoring_guide: str | None = None
    model: str | None = None
    include_input: bool = True


class RubricsFile(BaseModel):
    judge_model: str | None = None
    pass_threshold: float = 0.75
    criteria: list[RubricCriterion]


class CriterionResult(BaseModel):
    criterion: str
    score: float
    reason: str | None = None


class CaseResult(BaseModel):
    case: str
    tier: str
    score: float
    pass_: bool = Field(alias="pass", serialization_alias="pass")
    criteria: list[CriterionResult]
    output: str
    trace: dict[str, Any] = Field(default_factory=dict)
    elapsed_seconds: float

    model_config = {"populate_by_name": True}


class EvalRunReport(BaseModel):
    suite: str
    tier: str | None
    case_filter: str | None
    judge_model: str | None
    pass_threshold: float
    n_cases: int
    n_passed: int
    overall_pass: bool
    cases: list[CaseResult]
    started_at: str
    finished_at: str
