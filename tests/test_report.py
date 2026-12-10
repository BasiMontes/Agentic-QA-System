import json

import pytest

from agentic_qa.artifacts import RunStore
from agentic_qa.patch import propose_patch
from agentic_qa.report import ReportError, write_report
from agentic_qa.repo import RepoReader
from tests.test_patch import FakeClient, patch_payload, ready_store


def test_report_closes_a_failed_and_patched_run(tmp_path):
    store, repo = ready_store(tmp_path)
    propose_patch(
        store, RepoReader(repo), FakeClient([json.dumps(patch_payload())])
    )
    store.decide("patch", approved=True, decided_by="ana", note="looks right")

    path = write_report(store)

    assert path == store.dir / "report.md"
    text = path.read_text()
    assert text.startswith(f"# Run {store.run_id}")
    assert "`patch_approved`" in text
    assert "REQ-1 — Allergy-safe weekly menu" in text
    assert "AC-1" in text
    assert "SC-1" in text
    assert "Decided by ana." in text
    assert "TC-1" in text
    assert "tests/e2e/generated/tc-1.test.ts" in text
    assert "Verdict: **failed**" in text
    assert "`npx playwright test" in text
    assert "## Diagnosis" in text
    assert "[product_bug]" not in text
    assert "product_bug" in text
    assert "> Error: expect(received).toBe(expected)" in text
    assert "## Patch" in text
    assert "Fix the assertion in the generated spec." in text
    assert "See `patch.diff` for the exact diff." in text
    assert "`scope`: **approved** by ana" in text
    assert "`patch`: **approved** by ana" in text
    assert "Note: looks right" in text
    assert "- `patch.diff`" in text
    assert "- `report.md`" not in text


def test_report_includes_a_recommendation_with_no_patch(tmp_path):
    store, repo = ready_store(tmp_path)
    propose_patch(
        store,
        RepoReader(repo),
        FakeClient([json.dumps(patch_payload(recommendation="Fix the app."))]),
    )
    store.decide("patch", approved=True, decided_by="ana")

    text = write_report(store).read_text()

    assert "No patch in this repository. Recommendation:" in text
    assert "Fix the app." in text
    assert "- `patch.diff`" not in text


def test_report_is_allowed_after_a_rejected_patch(tmp_path):
    store, repo = ready_store(tmp_path)
    propose_patch(
        store, RepoReader(repo), FakeClient([json.dumps(patch_payload())])
    )
    store.decide("patch", approved=False, decided_by="ana", note="too broad")

    text = write_report(store).read_text()

    assert "`patch_rejected`" in text
    assert "`patch`: **rejected** by ana" in text
    assert "Note: too broad" in text


def test_report_for_a_passing_run_skips_diagnosis(tmp_path):
    store, _ = ready_store(
        tmp_path, diagnosis_approved=False, execution_passed=True
    )

    text = write_report(store).read_text()

    assert "`executed`" in text
    assert "Verdict: **passed**" in text
    assert "## Diagnosis" not in text
    assert "no diagnosis or patch was needed" in text


def test_report_refuses_a_failed_run_without_diagnosis(tmp_path):
    store, _ = ready_store(tmp_path, diagnosis_approved=False)

    with pytest.raises(ReportError, match="diagnose it"):
        write_report(store)


def test_report_refuses_an_unfinished_run(tmp_path):
    store = RunStore.create(tmp_path / "runs", "r1")
    store.start("# REQ-1\n")

    with pytest.raises(ReportError, match="finish the workflow"):
        write_report(store)
