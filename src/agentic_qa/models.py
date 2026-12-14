"""Stage contracts.

Every artifact the workflow exchanges is one of these models. A model that
returns free text is not a contract, so parsing rejects unknown fields and
traceability is enforced here instead of in a prompt.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Risk = Literal["low", "medium", "high"]
SPEC_PATH_PATTERN = r"^tests/e2e/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_.-]+)*\.test\.ts$"
ScenarioType = Literal[
    "happy_path",
    "error",
    "edge",
    "security",
    "accessibility",
    "performance",
]
FailureCategory = Literal[
    "product_bug",
    "test_defect",
    "environment",
    "ambiguous_requirement",
]
PremiseSource = Literal[
    "requirement",
    "profile",
    "database",
    "execution",
    "spec",
    "plan",
    "unknown",
]
# Only the requirement is available to the diagnosis stage as a source that the
# generated spec did not write. Profile and database values are not fetched yet,
# and execution logs repeat whatever the test asserted, so they cannot verify an
# input premise. Extend this set only when the stage actually receives the data.
INDEPENDENT_PREMISE_SOURCES = frozenset({"requirement"})
GateName = Literal["scope", "test_plan", "diff", "failure_analysis", "patch", "merge"]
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
    "awaiting_diff_approval",
    "diff_approved",
    "diff_rejected",
    "applied",
    "executed",
    "awaiting_failure_analysis_approval",
    "failure_analysis_approved",
    "failure_analysis_rejected",
    "awaiting_patch_approval",
    "patch_approved",
    "patch_rejected",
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


class GeneratedFile(StrictModel):
    """One proposed Playwright spec file. Content is source code, not prose."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    path: str = Field(pattern=SPEC_PATH_PATTERN)
    case_ids: list[str] = Field(min_length=1)
    content: str = Field(min_length=1)

    @field_validator("path")
    @classmethod
    def _path_stays_inside(cls, path: str) -> str:
        if ".." in PurePosixPath(path).parts:
            raise ValueError(f"path traversal in generated file: {path!r}")
        return path

    @field_validator("case_ids")
    @classmethod
    def _case_ids_are_valid(cls, ids: list[str]) -> list[str]:
        if len(ids) != len(set(ids)):
            raise ValueError("case ids must be unique within a generated file")
        for case_id in ids:
            if not case_id.startswith("TC-") or not case_id[3:].isdigit():
                raise ValueError(f"invalid test case id: {case_id!r}")
        return ids

    @field_validator("content")
    @classmethod
    def _source_shape(cls, content: str) -> str:
        if not content.strip():
            raise ValueError("a generated file needs content")
        return content.strip("\n") + "\n"


class DiffProposal(StrictModel):
    """A reviewable proposal. Nothing here has been written to the repository."""

    files: list[GeneratedFile] = Field(min_length=1)
    open_questions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _one_file_per_case(self) -> DiffProposal:
        paths = [file.path for file in self.files]
        if len(paths) != len(set(paths)):
            raise ValueError("generated file paths must be unique")
        case_ids = [case_id for file in self.files for case_id in file.case_ids]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("a test case may be generated in only one file")
        return self


class AppliedFile(StrictModel):
    path: str = Field(pattern=SPEC_PATH_PATTERN)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: int = Field(ge=1)


class ApplyResult(StrictModel):
    """Proof of what the apply stage wrote, and where."""

    repo: str = Field(min_length=1)
    files: list[AppliedFile] = Field(min_length=1)
    applied_at: datetime


class ExecutionResult(StrictModel):
    """What happened when the applied specs were run. Reality, not a proposal."""

    repo: str = Field(min_length=1)
    command: list[str] = Field(min_length=1)
    paths: list[str] = Field(min_length=1)
    started_at: datetime
    finished_at: datetime
    duration_ms: int = Field(ge=0)
    exit_code: int
    timed_out: bool = False
    passed: bool

    @field_validator("paths")
    @classmethod
    def _paths_are_specs(cls, paths: list[str]) -> list[str]:
        if len(paths) != len(set(paths)):
            raise ValueError("executed spec paths must be unique")
        for path in paths:
            if not re.fullmatch(SPEC_PATH_PATTERN, path):
                raise ValueError(f"invalid spec path: {path!r}")
        return paths

    @model_validator(mode="after")
    def _passed_matches_the_run(self) -> ExecutionResult:
        if self.passed != (self.exit_code == 0 and not self.timed_out):
            raise ValueError("passed must reflect exit_code and timed_out")
        return self


class Premise(StrictModel):
    """One input datum the test assumes, and where that datum comes from.

    A `product_bug` claim is only allowed when every premise is verified by the
    requirement. The generated spec, the plan and the execution log cannot
    verify an input datum; profile and database values are not fetched yet.
    """

    claim: str = Field(min_length=1)
    source: PremiseSource
    verified: bool


class FailureFinding(StrictModel):
    """One cause of failure, tied to a spec and to quoted evidence."""

    test: str = Field(pattern=SPEC_PATH_PATTERN)
    category: FailureCategory
    summary: str = Field(min_length=1)
    evidence: list[str] = Field(min_length=1)
    premises: list[Premise] = Field(default_factory=list)

    @field_validator("evidence")
    @classmethod
    def _evidence_is_not_blank(cls, lines: list[str]) -> list[str]:
        if any(not line for line in lines):
            raise ValueError("evidence lines cannot be blank")
        return lines


class FailureAnalysis(StrictModel):
    """A diagnosis of a failed execution. It proposes, it does not fix."""

    findings: list[FailureFinding] = Field(min_length=1)
    open_questions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _one_finding_per_spec(self) -> FailureAnalysis:
        tests = [finding.test for finding in self.findings]
        if len(tests) != len(set(tests)):
            raise ValueError("at most one finding per spec path")
        return self


class PatchFile(StrictModel):
    """One file replaced as a whole. The diff is computed by code, not the model."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    path: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    content: str = Field(min_length=1)

    @field_validator("path")
    @classmethod
    def _path_stays_inside(cls, path: str) -> str:
        pure = PurePosixPath(path)
        if pure.is_absolute() or ".." in pure.parts or not pure.parts:
            raise ValueError(f"invalid repository path: {path!r}")
        return path

    @field_validator("content")
    @classmethod
    def _content_is_not_blank(cls, content: str) -> str:
        if not content.strip():
            raise ValueError("patched content cannot be blank")
        return content


class PatchProposal(StrictModel):
    """A proposed remediation: a patch, or a recommendation when no patch fits."""

    summary: str = Field(min_length=1)
    files: list[PatchFile] = Field(default_factory=list)
    recommendation: str | None = None
    open_questions: list[str] = Field(default_factory=list)

    @field_validator("recommendation")
    @classmethod
    def _recommendation_is_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value:
            raise ValueError("a recommendation cannot be blank")
        return value

    @model_validator(mode="after")
    def _patch_or_recommendation(self) -> PatchProposal:
        if bool(self.files) == bool(self.recommendation):
            raise ValueError("propose files or a recommendation, exactly one")
        paths = [file.path for file in self.files]
        if len(paths) != len(set(paths)):
            raise ValueError("a patch may replace each file only once")
        return self


class PatchFileRecord(PatchFile):
    base_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class PatchResult(StrictModel):
    """What the patch stage proposed, with the base hash it was built against."""

    repo: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    files: list[PatchFileRecord] = Field(default_factory=list)
    recommendation: str | None = None
    open_questions: list[str] = Field(default_factory=list)
    proposed_at: datetime

    @model_validator(mode="after")
    def _patch_or_recommendation(self) -> PatchResult:
        if bool(self.files) == bool(self.recommendation):
            raise ValueError("a patch result carries files or a recommendation")
        return self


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
    stage: Literal[
        "analyze", "plan", "diff", "apply", "execute", "diagnose", "patch"
    ] = "analyze"
    status: RunStatus = "running"
    created_at: datetime
    updated_at: datetime
    calls: list[ModelCall] = Field(default_factory=list)
    error: str | None = None
