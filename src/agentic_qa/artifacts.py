"""Run artifact store.

The agent's memory is the artifact store, not the chat history. Every run owns
a directory whose name is validated (no path traversal) and whose files are
written atomically, so a crash never leaves a half-written contract.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from difflib import unified_diff
from pathlib import Path
from uuid import uuid4

from .models import (
    AnalysisOutput,
    ApplyResult,
    DiffProposal,
    ExecutionResult,
    FailureAnalysis,
    GateDecision,
    ModelCall,
    PatchResult,
    RepoContext,
    RunRecord,
    ScenarioSelection,
    TestPlan,
)

RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
ANALYSIS_FILE = "analysis.json"
DECISIONS_FILE = "decisions.json"
RUN_FILE = "run.json"
INPUT_FILE = "requirement.md"
RAW_OUTPUT_FILE = "raw_model_output.txt"
RAW_PLAN_OUTPUT_FILE = "raw_model_output_plan.txt"
RAW_DIFF_OUTPUT_FILE = "raw_model_output_diff.txt"
SELECTION_FILE = "selection.json"
PLAN_FILE = "plan.json"
REPO_CONTEXT_FILE = "repo_context.json"
REPO_CONTEXT_DIFF_FILE = "repo_context_diff.json"
DIFF_FILE = "diff.json"
DIFF_PATCH_FILE = "diff.patch"
APPLY_FILE = "apply.json"
EXECUTION_FILE = "execution.json"
EXECUTION_STDOUT_FILE = "execution_stdout.txt"
EXECUTION_STDERR_FILE = "execution_stderr.txt"
FAILURE_ANALYSIS_FILE = "failure_analysis.json"
RAW_DIAGNOSIS_OUTPUT_FILE = "raw_model_output_diagnosis.txt"
PATCH_FILE = "patch.json"
PATCH_DIFF_FILE = "patch.diff"
REPO_CONTEXT_PATCH_FILE = "repo_context_patch.json"
RAW_PATCH_OUTPUT_FILE = "raw_model_output_patch.txt"
REPORT_FILE = "report.md"

GATE_STATES = {
    "scope": ("awaiting_scope_approval", "scope_approved", "scope_rejected"),
    "test_plan": (
        "awaiting_test_plan_approval",
        "test_plan_approved",
        "test_plan_rejected",
    ),
    "diff": ("awaiting_diff_approval", "diff_approved", "diff_rejected"),
    "failure_analysis": (
        "awaiting_failure_analysis_approval",
        "failure_analysis_approved",
        "failure_analysis_rejected",
    ),
    "patch": (
        "awaiting_patch_approval",
        "patch_approved",
        "patch_rejected",
    ),
}


class RunStoreError(RuntimeError):
    pass


class GateError(RuntimeError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _validate_run_id(run_id: str) -> str:
    if not RUN_ID_PATTERN.match(run_id) or ".." in run_id:
        raise RunStoreError(f"invalid run id: {run_id!r}")
    return run_id


def _write_json(path: Path, payload: object) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    os.replace(tmp, path)


def render_patch(diff: DiffProposal) -> str:
    """Render the proposal as a new-file patch a reviewer can apply or read."""
    chunks: list[str] = []
    for file in diff.files:
        chunks.append(f"diff --git a/{file.path} b/{file.path}")
        chunks.append("new file mode 100644")
        chunks.extend(
            unified_diff(
                [],
                file.content.splitlines(),
                fromfile="/dev/null",
                tofile=f"b/{file.path}",
                lineterm="",
            )
        )
    return "\n".join(chunks) + "\n"


def render_replacement_patch(files: list[tuple[str, str, str]]) -> str:
    """Render full-file replacements as a unified diff against the current content."""
    chunks: list[str] = []
    for path, before, after in files:
        chunks.append(f"diff --git a/{path} b/{path}")
        chunks.extend(
            unified_diff(
                before.splitlines(),
                after.splitlines(),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
                lineterm="",
            )
        )
    return "\n".join(chunks) + "\n"


class RunStore:
    def __init__(self, root: Path, run_id: str) -> None:
        self.root = Path(root)
        self.run_id = _validate_run_id(run_id)
        self.dir = self.root / self.run_id

    @classmethod
    def create(cls, root: Path, run_id: str | None = None) -> RunStore:
        run_id = run_id or (
            _now().strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:6]
        )
        store = cls(root, run_id)
        if store.dir.exists():
            raise RunStoreError(f"run already exists: {run_id}")
        store.dir.mkdir(parents=True)
        return store

    @classmethod
    def load(cls, root: Path, run_id: str) -> RunStore:
        store = cls(root, run_id)
        if not store.dir.is_dir():
            raise RunStoreError(f"run not found: {run_id}")
        return store

    def path(self, name: str) -> Path:
        return self.dir / name

    def start(self, requirement_markdown: str) -> RunRecord:
        self.path(INPUT_FILE).write_text(requirement_markdown, encoding="utf-8")
        now = _now()
        record = RunRecord(
            run_id=self.run_id, status="running", created_at=now, updated_at=now
        )
        _write_json(self.path(RUN_FILE), record.model_dump(mode="json"))
        _write_json(
            self.path(DECISIONS_FILE),
            [GateDecision(gate="scope", status="pending").model_dump(mode="json")],
        )
        return record

    def record(self) -> RunRecord:
        return RunRecord.model_validate(
            json.loads(self.path(RUN_FILE).read_text(encoding="utf-8"))
        )

    def decisions(self) -> list[GateDecision]:
        raw = json.loads(self.path(DECISIONS_FILE).read_text(encoding="utf-8"))
        return [GateDecision.model_validate(item) for item in raw]

    def analysis(self) -> AnalysisOutput:
        return AnalysisOutput.model_validate(
            json.loads(self.path(ANALYSIS_FILE).read_text(encoding="utf-8"))
        )

    def selection(self) -> ScenarioSelection:
        return ScenarioSelection.model_validate(
            json.loads(self.path(SELECTION_FILE).read_text(encoding="utf-8"))
        )

    def plan(self) -> TestPlan:
        return TestPlan.model_validate(
            json.loads(self.path(PLAN_FILE).read_text(encoding="utf-8"))
        )

    def diff(self) -> DiffProposal:
        return DiffProposal.model_validate(
            json.loads(self.path(DIFF_FILE).read_text(encoding="utf-8"))
        )

    def apply_result(self) -> ApplyResult:
        return ApplyResult.model_validate(
            json.loads(self.path(APPLY_FILE).read_text(encoding="utf-8"))
        )

    def execution(self) -> ExecutionResult:
        return ExecutionResult.model_validate(
            json.loads(self.path(EXECUTION_FILE).read_text(encoding="utf-8"))
        )

    def failure_analysis(self) -> FailureAnalysis:
        return FailureAnalysis.model_validate(
            json.loads(self.path(FAILURE_ANALYSIS_FILE).read_text(encoding="utf-8"))
        )

    def patch_result(self) -> PatchResult:
        return PatchResult.model_validate(
            json.loads(self.path(PATCH_FILE).read_text(encoding="utf-8"))
        )

    def _save_record(self, record: RunRecord, **changes: object) -> RunRecord:
        payload = record.model_dump(mode="json")
        payload.update(changes)
        payload["updated_at"] = _now().isoformat()
        updated = RunRecord.model_validate(payload)
        _write_json(self.path(RUN_FILE), updated.model_dump(mode="json"))
        return updated

    def complete_analysis(
        self, output: AnalysisOutput, calls: list[ModelCall]
    ) -> RunRecord:
        _write_json(self.path(ANALYSIS_FILE), output.model_dump(mode="json"))
        record = self.record()
        return self._save_record(
            record, status="awaiting_scope_approval", calls=record.calls + calls
        )

    def select(
        self, selected: list[str], decided_by: str, note: str | None = None
    ) -> ScenarioSelection:
        record = self.record()
        if record.status != "scope_approved":
            raise GateError(
                f"run {self.run_id} is {record.status}, not scope_approved"
            )
        selection = ScenarioSelection(
            selected=selected, decided_by=decided_by, decided_at=_now(), note=note
        )
        known = {scenario.id for scenario in self.analysis().scenarios.scenarios}
        unknown = [item for item in selection.selected if item not in known]
        if unknown:
            raise GateError("unknown scenario ids: " + ", ".join(unknown))
        _write_json(self.path(SELECTION_FILE), selection.model_dump(mode="json"))
        self._save_record(record, status="scenarios_selected")
        return selection

    def complete_plan(self, plan: TestPlan, calls: list[ModelCall]) -> RunRecord:
        record = self.record()
        if record.status != "scenarios_selected":
            raise GateError(
                f"run {self.run_id} is {record.status}, not scenarios_selected"
            )
        _write_json(self.path(PLAN_FILE), plan.model_dump(mode="json"))
        decisions = self.decisions()
        if not any(decision.gate == "test_plan" for decision in decisions):
            decisions.append(GateDecision(gate="test_plan", status="pending"))
            _write_json(
                self.path(DECISIONS_FILE),
                [item.model_dump(mode="json") for item in decisions],
            )
        return self._save_record(
            record,
            status="awaiting_test_plan_approval",
            stage="plan",
            calls=record.calls + calls,
        )

    def complete_diff(self, diff: DiffProposal, calls: list[ModelCall]) -> RunRecord:
        record = self.record()
        if record.status != "test_plan_approved":
            raise GateError(
                f"run {self.run_id} is {record.status}, not test_plan_approved"
            )
        _write_json(self.path(DIFF_FILE), diff.model_dump(mode="json"))
        self.path(DIFF_PATCH_FILE).write_text(render_patch(diff), encoding="utf-8")
        decisions = self.decisions()
        if not any(decision.gate == "diff" for decision in decisions):
            decisions.append(GateDecision(gate="diff", status="pending"))
            _write_json(
                self.path(DECISIONS_FILE),
                [item.model_dump(mode="json") for item in decisions],
            )
        return self._save_record(
            record,
            status="awaiting_diff_approval",
            stage="diff",
            calls=record.calls + calls,
        )

    def complete_apply(self, result: ApplyResult) -> RunRecord:
        record = self.record()
        if record.status != "diff_approved":
            raise GateError(f"run {self.run_id} is {record.status}, not diff_approved")
        _write_json(self.path(APPLY_FILE), result.model_dump(mode="json"))
        return self._save_record(record, status="applied", stage="apply")

    def complete_execution(self, result: ExecutionResult) -> RunRecord:
        record = self.record()
        if record.status != "applied":
            raise GateError(f"run {self.run_id} is {record.status}, not applied")
        _write_json(self.path(EXECUTION_FILE), result.model_dump(mode="json"))
        return self._save_record(record, status="executed", stage="execute")

    def save_execution_logs(self, stdout: str, stderr: str) -> None:
        self.path(EXECUTION_STDOUT_FILE).write_text(stdout, encoding="utf-8")
        self.path(EXECUTION_STDERR_FILE).write_text(stderr, encoding="utf-8")

    def complete_patch(
        self, result: PatchResult, patch_text: str | None, calls: list[ModelCall]
    ) -> RunRecord:
        record = self.record()
        if record.status != "failure_analysis_approved":
            raise GateError(
                f"run {self.run_id} is {record.status}, "
                "not failure_analysis_approved"
            )
        _write_json(self.path(PATCH_FILE), result.model_dump(mode="json"))
        if patch_text is not None:
            self.path(PATCH_DIFF_FILE).write_text(patch_text, encoding="utf-8")
        decisions = self.decisions()
        if not any(decision.gate == "patch" for decision in decisions):
            decisions.append(GateDecision(gate="patch", status="pending"))
            _write_json(
                self.path(DECISIONS_FILE),
                [item.model_dump(mode="json") for item in decisions],
            )
        return self._save_record(
            record,
            status="awaiting_patch_approval",
            stage="patch",
            calls=record.calls + calls,
        )

    def save_report(self, markdown: str) -> Path:
        path = self.path(REPORT_FILE)
        path.write_text(markdown, encoding="utf-8")
        return path

    def complete_failure_analysis(
        self, analysis: FailureAnalysis, calls: list[ModelCall]
    ) -> RunRecord:
        record = self.record()
        if record.status != "executed":
            raise GateError(f"run {self.run_id} is {record.status}, not executed")
        _write_json(
            self.path(FAILURE_ANALYSIS_FILE), analysis.model_dump(mode="json")
        )
        decisions = self.decisions()
        if not any(decision.gate == "failure_analysis" for decision in decisions):
            decisions.append(GateDecision(gate="failure_analysis", status="pending"))
            _write_json(
                self.path(DECISIONS_FILE),
                [item.model_dump(mode="json") for item in decisions],
            )
        return self._save_record(
            record,
            status="awaiting_failure_analysis_approval",
            stage="diagnose",
            calls=record.calls + calls,
        )

    def retry_diagnosis(self) -> RunRecord:
        """Reopen a run whose execution finished but whose diagnosis is unusable.

        The execution artifacts are immutable, so a failed or still-unapproved
        diagnose stage can be retried from them after a validator or model
        defect is fixed. Any other stage stays where it is: the code it would
        diagnose was not written or not executed.
        """
        record = self.record()
        retryable = record.status in {
            "failed",
            "awaiting_failure_analysis_approval",
        }
        if not retryable or record.stage != "diagnose":
            raise GateError(
                f"run {self.run_id} is {record.status} at {record.stage}, "
                "not a failed or unapproved diagnose"
            )
        if not self.path(EXECUTION_FILE).exists():
            raise GateError(
                f"run {self.run_id} has no execution artifact to diagnose"
            )
        return self._save_record(
            record, status="executed", stage="execute", error=None
        )

    def fail(
        self, error: str, calls: list[ModelCall], stage: str | None = None
    ) -> RunRecord:
        changes: dict[str, object] = {
            "status": "failed",
            "calls": calls,
            "error": error,
        }
        if stage:
            changes["stage"] = stage
        return self._save_record(self.record(), **changes)

    def save_raw_output(self, raw: str, name: str = RAW_OUTPUT_FILE) -> None:
        self.path(name).write_text(raw, encoding="utf-8")

    def save_repo_context(self, context: RepoContext, name: str = REPO_CONTEXT_FILE) -> None:
        _write_json(self.path(name), context.model_dump(mode="json"))

    def decide(
        self, gate: str, approved: bool, decided_by: str, note: str | None = None
    ) -> GateDecision:
        states = GATE_STATES.get(gate)
        if states is None:
            raise GateError(f"unknown gate {gate!r}")
        awaiting, approved_status, rejected_status = states
        record = self.record()
        if record.status != awaiting:
            raise GateError(
                f"run {self.run_id} is {record.status}, not {awaiting}"
            )
        decisions = self.decisions()
        current = next((item for item in decisions if item.gate == gate), None)
        if current is None or current.status != "pending":
            raise GateError(f"gate {gate!r} is not pending")

        if not approved and not note:
            raise GateError("a rejected gate needs a note explaining why")
        if approved and not note and gate == "scope":
            blocking = [
                ambiguity
                for ambiguity in self.analysis().scenarios.ambiguities
                if ambiguity.blocking
            ]
            if blocking:
                ids = ", ".join(ambiguity.id for ambiguity in blocking)
                raise GateError(
                    f"this run has blocking ambiguities ({ids}); "
                    "approve with --note recording how they were resolved"
                )

        decision = GateDecision(
            gate=gate,
            status="approved" if approved else "rejected",
            decided_by=decided_by,
            decided_at=_now(),
            note=note,
        )
        decisions = [decision if item.gate == gate else item for item in decisions]
        _write_json(
            self.path(DECISIONS_FILE),
            [item.model_dump(mode="json") for item in decisions],
        )
        self._save_record(record, status=approved_status if approved else rejected_status)
        return decision
