from pathlib import Path

import pytest

from agentic_qa.artifacts import GateError, RunStore, RunStoreError
from tests.factories import analysis_output, make_diff, make_plan, model_calls

REQUIREMENT = "# REQ-1 Allergy-safe weekly menu\n\n## Acceptance criteria\n- AC-1 ..."


def make_store(tmp_path: Path) -> RunStore:
    store = RunStore.create(tmp_path, "run-001")
    store.start(REQUIREMENT)
    return store


def test_run_id_rejects_path_traversal(tmp_path: Path):
    with pytest.raises(RunStoreError, match="invalid run id"):
        RunStore.create(tmp_path, "../evil")


def test_duplicate_run_id_is_rejected(tmp_path: Path):
    RunStore.create(tmp_path, "run-001")

    with pytest.raises(RunStoreError, match="already exists"):
        RunStore.create(tmp_path, "run-001")


def test_start_snapshots_input_and_opens_scope_gate(tmp_path: Path):
    store = make_store(tmp_path)

    assert (store.dir / "requirement.md").read_text() == REQUIREMENT
    record = store.record()
    assert record.status == "running"
    assert [decision.status for decision in store.decisions()] == ["pending"]


def test_complete_analysis_records_calls_and_waits_for_scope(tmp_path: Path):
    store = make_store(tmp_path)

    store.complete_analysis(analysis_output(), model_calls())

    record = store.record()
    assert record.status == "awaiting_scope_approval"
    assert record.calls[0].prompt_tokens == 100
    assert store.analysis().scenarios.scenarios[0].id == "SC-1"


def test_scope_approval_is_recorded_and_single_use(tmp_path: Path):
    store = make_store(tmp_path)
    store.complete_analysis(analysis_output(), model_calls())

    decision = store.decide(
        "scope", approved=True, decided_by="ana", note="trace amounts included"
    )

    assert decision.status == "approved"
    assert store.record().status == "scope_approved"
    assert store.decisions()[0].decided_by == "ana"
    with pytest.raises(GateError, match="not awaiting_scope_approval"):
        store.decide("scope", approved=True, decided_by="ana", note="again")


def test_approval_needs_a_note_when_ambiguities_block(tmp_path: Path):
    store = make_store(tmp_path)
    store.complete_analysis(analysis_output(), model_calls())

    with pytest.raises(GateError, match="blocking ambiguities \\(AM-1\\)"):
        store.decide("scope", approved=True, decided_by="ana")


def test_rejection_needs_a_note(tmp_path: Path):
    store = make_store(tmp_path)
    store.complete_analysis(analysis_output(), model_calls())

    with pytest.raises(GateError, match="needs a note"):
        store.decide("scope", approved=False, decided_by="ana")


def test_gate_not_reached_is_refused(tmp_path: Path):
    store = make_store(tmp_path)

    with pytest.raises(GateError, match="unknown gate"):
        store.decide("merge", approved=True, decided_by="ana")


def test_failure_keeps_error_and_raw_output(tmp_path: Path):
    store = make_store(tmp_path)

    store.save_raw_output("{not json")
    store.fail("model returned invalid JSON", model_calls())

    assert store.record().status == "failed"
    assert "invalid JSON" in store.record().error
    assert (store.dir / "raw_model_output.txt").read_text() == "{not json"


def approved_store(tmp_path: Path) -> RunStore:
    store = make_store(tmp_path)
    store.complete_analysis(analysis_output(), model_calls())
    store.decide("scope", approved=True, decided_by="ana", note="resolved")
    return store


def test_selection_requires_approved_scope(tmp_path: Path):
    store = make_store(tmp_path)
    store.complete_analysis(analysis_output(), model_calls())

    with pytest.raises(GateError, match="not scope_approved"):
        store.select(["SC-1"], decided_by="ana")


def test_selection_rejects_unknown_scenarios(tmp_path: Path):
    store = approved_store(tmp_path)

    with pytest.raises(GateError, match="unknown scenario ids: SC-9"):
        store.select(["SC-1", "SC-9"], decided_by="ana")


def test_selection_unlocks_the_plan_and_its_gate(tmp_path: Path):
    store = approved_store(tmp_path)

    selection = store.select(["SC-1"], decided_by="ana", note="highest risk")

    assert selection.selected == ["SC-1"]
    assert store.record().status == "scenarios_selected"

    store.complete_plan(make_plan(selected=("SC-1",)), model_calls())

    record = store.record()
    assert record.status == "awaiting_test_plan_approval"
    assert record.stage == "plan"
    assert [(d.gate, d.status) for d in store.decisions()] == [
        ("scope", "approved"),
        ("test_plan", "pending"),
    ]

    decision = store.decide("test_plan", approved=True, decided_by="ana")
    assert decision.gate == "test_plan"
    assert store.record().status == "test_plan_approved"
    with pytest.raises(GateError, match="not awaiting_test_plan_approval"):
        store.decide("test_plan", approved=True, decided_by="ana")


def test_plan_needs_a_selection_first(tmp_path: Path):
    store = approved_store(tmp_path)

    with pytest.raises(GateError, match="not scenarios_selected"):
        store.complete_plan(make_plan(), model_calls())


def planned_store(tmp_path: Path) -> RunStore:
    store = approved_store(tmp_path)
    store.select(["SC-1"], decided_by="ana")
    store.complete_plan(make_plan(selected=("SC-1",)), model_calls())
    store.decide("test_plan", approved=True, decided_by="ana")
    return store


def test_diff_needs_an_approved_plan(tmp_path: Path):
    store = approved_store(tmp_path)
    store.select(["SC-1"], decided_by="ana")

    with pytest.raises(GateError, match="not test_plan_approved"):
        store.complete_diff(make_diff(("TC-1",)), model_calls())


def test_diff_is_stored_as_an_artifact_and_a_patch(tmp_path: Path):
    store = planned_store(tmp_path)

    store.complete_diff(make_diff(("TC-1",)), model_calls())

    record = store.record()
    assert record.status == "awaiting_diff_approval"
    assert record.stage == "diff"
    assert len(record.calls) == 3
    assert store.diff().files[0].case_ids == ["TC-1"]
    patch = (store.dir / "diff.patch").read_text()
    assert "diff --git a/tests/e2e/generated/tc-1.test.ts" in patch
    assert "new file mode 100644" in patch
    assert '@@ -0,0 +1,' in patch
    assert [(d.gate, d.status) for d in store.decisions()] == [
        ("scope", "approved"),
        ("test_plan", "approved"),
        ("diff", "pending"),
    ]

    store.decide("diff", approved=True, decided_by="ana")
    assert store.record().status == "diff_approved"


def test_a_rejected_diff_needs_a_note(tmp_path: Path):
    store = planned_store(tmp_path)
    store.complete_diff(make_diff(("TC-1",)), model_calls())

    with pytest.raises(GateError, match="needs a note"):
        store.decide("diff", approved=False, decided_by="ana")
