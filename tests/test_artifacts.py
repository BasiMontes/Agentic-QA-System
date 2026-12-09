from pathlib import Path

import pytest

from agentic_qa.artifacts import GateError, RunStore, RunStoreError
from tests.factories import analysis_output, model_calls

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
    with pytest.raises(GateError, match="not awaiting scope approval"):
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

    with pytest.raises(GateError, match="not reached"):
        store.decide("merge", approved=True, decided_by="ana")


def test_failure_keeps_error_and_raw_output(tmp_path: Path):
    store = make_store(tmp_path)

    store.save_raw_output("{not json")
    store.fail("model returned invalid JSON", model_calls())

    assert store.record().status == "failed"
    assert "invalid JSON" in store.record().error
    assert (store.dir / "raw_model_output.txt").read_text() == "{not json"
