"""Stage contracts.

Every artifact the workflow exchanges is one of these models. A model that
returns free text is not a contract, so parsing rejects unknown fields and
traceability is enforced here instead of in a prompt.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Risk = Literal["low", "medium", "high"]
ScenarioType = Literal[
    "happy_path",
    "error",
    "edge",
    "security",
    "accessibility",
    "performance",
]
GateName = Literal["scope", "test_plan", "diff", "merge"]
GateStatus = Literal["pending", "approved", "rejected"]
RunStatus = Literal[
    "running",
    "awaiting_scope_approval",
    "scope_approved",
    "scope_rejected",
    "scenarios_selected",
    "awaiting_test_plan_approval",
    "test_plan_approved",
    "test_plan_rejected",
    "failed",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AcceptanceCriterion(StrictModel):
    id: str = Field(pattern=r"^AC-\d+$")
    text: str = Field(min_length=1)


class Ambiguity(StrictModel):
    id: str = Field(pattern=r"^AM-\d+$")
    question: str = Field(min_length=1)
    impact: Risk
    blocking: bool = False


class Assumption(StrictModel):
    id: str = Field(pattern=r"^AS-\d+$")
    statement: str = Field(min_length=1)
    rationale: str = Field(min_length=1)


class Requirement(StrictModel):
    id: str = Field(pattern=r"^REQ-\d+$")
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    acceptance_criteria: list[AcceptanceCriterion] = Field(min_length=1)

    @model_validator(mode="after")
    def _criterion_ids_unique(self) -> Requirement:
        ids = [criterion.id for criterion in self.acceptance_criteria]
        if len(ids) != len(set(ids)):
            raise ValueError("acceptance criterion ids must be unique")
        return self


class Scenario(StrictModel):
    id: str = Field(pattern=r"^SC-\d+$")
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    requirement_ref: str = Field(pattern=r"^AC-\d+$")
    type: ScenarioType
    risk: Risk
    rank: int = Field(ge=1)
    rationale: str = Field(min_length=1)


class ScenarioList(StrictModel):
    scenarios: list[Scenario] = Field(min_length=1)
    assumptions: list[Assumption] = Field(default_factory=list)
    ambiguities: list[Ambiguity] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> ScenarioList:
        ids = [scenario.id for scenario in self.scenarios]
        if len(ids) != len(set(ids)):
            raise ValueError("scenario ids must be unique")
        ranks = sorted(scenario.rank for scenario in self.scenarios)
        if ranks != list(range(1, len(ranks) + 1)):
            raise ValueError("scenario ranks must be unique and contiguous starting at 1")
        return self


class AnalysisOutput(StrictModel):
    """What the analyze stage must produce, as a single validated artifact."""

    requirement: Requirement
    scenarios: ScenarioList

    @model_validator(mode="after")
    def _traceable(self) -> AnalysisOutput:
        criterion_ids = {criterion.id for criterion in self.requirement.acceptance_criteria}
        dangling = {
            scenario.requirement_ref
            for scenario in self.scenarios.scenarios
            if scenario.requirement_ref not in criterion_ids
        }
        if dangling:
            raise ValueError(
                "scenarios reference unknown acceptance criteria: "
                + ", ".join(sorted(dangling))
            )
        return self


class ScenarioSelection(StrictModel):
    selected: list[str] = Field(min_length=1)
    decided_by: str = Field(min_length=1)
    decided_at: datetime
    note: str | None = None

    @field_validator("selected")
    @classmethod
    def _valid_scenario_ids(cls, ids: list[str]) -> list[str]:
        if len(ids) != len(set(ids)):
            raise ValueError("selected scenario ids must be unique")
        for scenario_id in ids:
            if not scenario_id.startswith("SC-") or not scenario_id[3:].isdigit():
                raise ValueError(f"invalid scenario id: {scenario_id!r}")
        return ids


class TestCase(StrictModel):
    id: str = Field(pattern=r"^TC-\d+$")
    scenario_ref: str = Field(pattern=r"^SC-\d+$")
    title: str = Field(min_length=1)
    preconditions: list[str] = Field(min_length=1)
    steps: list[str] = Field(min_length=1)
    data: dict[str, str] = Field(default_factory=dict)
    expected: str = Field(min_length=1)
    framework_files: list[str] = Field(min_length=1)
    automation_notes: str = ""


class TestPlan(StrictModel):
    cases: list[TestCase] = Field(min_length=1)
    open_questions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _case_ids_unique(self) -> TestPlan:
        ids = [case.id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("test case ids must be unique")
        return self


class RepoContext(StrictModel):
    """What the plan stage actually read from the repository, for audit."""

    files: list[str] = Field(min_length=1)
    truncated: list[str] = Field(default_factory=list)
    total_chars: int = Field(ge=0)


class ModelCall(StrictModel):
    provider: str
    model: str
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    cost_usd: float = Field(ge=0)
    latency_ms: int = Field(ge=0)


class GateDecision(StrictModel):
    gate: GateName
    status: GateStatus
    decided_by: str | None = None
    decided_at: datetime | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _decision_is_complete(self) -> GateDecision:
        if self.status == "pending":
            if self.decided_by or self.decided_at:
                raise ValueError("a pending gate cannot carry a decision")
        elif not self.decided_by or not self.decided_at:
            raise ValueError("a decided gate needs decided_by and decided_at")
        return self


class RunRecord(StrictModel):
    run_id: str
    stage: Literal["analyze", "plan"] = "analyze"
    status: RunStatus = "running"
    created_at: datetime
    updated_at: datetime
    calls: list[ModelCall] = Field(default_factory=list)
    error: str | None = None
