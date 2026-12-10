import pytest
from pydantic import ValidationError

from agentic_qa.models import (
    AnalysisOutput,
    ExecutionResult,
    FailureAnalysis,
    GateDecision,
    PatchProposal,
    Requirement,
    DiffProposal,
)
from tests.factories import ANALYSIS_PAYLOAD as VALID
from tests.factories import diff_payload

def test_valid_analysis_is_traceable():
    output = AnalysisOutput.model_validate(VALID)

    assert output.requirement.acceptance_criteria[0].id == "AC-1"
    assert output.scenarios.scenarios[0].requirement_ref == "AC-1"


def test_unknown_acceptance_criterion_is_rejected():
    payload = AnalysisOutput.model_validate(VALID).model_dump(mode="json")
    payload["scenarios"]["scenarios"][0]["requirement_ref"] = "AC-99"

    with pytest.raises(ValidationError, match="unknown acceptance criteria"):
        AnalysisOutput.model_validate(payload)


def test_duplicate_scenario_ids_are_rejected():
    payload = AnalysisOutput.model_validate(VALID).model_dump(mode="json")
    payload["scenarios"]["scenarios"][1]["id"] = "SC-1"

    with pytest.raises(ValidationError, match="scenario ids must be unique"):
        AnalysisOutput.model_validate(payload)


def test_ranks_must_be_contiguous():
    payload = AnalysisOutput.model_validate(VALID).model_dump(mode="json")
    payload["scenarios"]["scenarios"][1]["rank"] = 7

    with pytest.raises(ValidationError, match="ranks must be unique and contiguous"):
        AnalysisOutput.model_validate(payload)


def test_unknown_fields_are_rejected():
    payload = AnalysisOutput.model_validate(VALID).model_dump(mode="json")
    payload["requirement"]["notes"] = "free text is not a contract"

    with pytest.raises(ValidationError, match="extra_forbidden"):
        AnalysisOutput.model_validate(payload)


def test_requirement_needs_at_least_one_criterion():
    payload = AnalysisOutput.model_validate(VALID).model_dump(mode="json")
    payload["requirement"]["acceptance_criteria"] = []

    with pytest.raises(ValidationError):
        Requirement.model_validate(payload["requirement"])


def test_pending_gate_cannot_carry_a_decision():
    with pytest.raises(ValidationError, match="cannot carry a decision"):
        GateDecision(gate="scope", status="pending", decided_by="ana")


def test_decided_gate_needs_authorship():
    with pytest.raises(ValidationError, match="needs decided_by"):
        GateDecision(gate="scope", status="approved")


def test_generated_file_preserves_source_whitespace():
    payload = diff_payload(("TC-1",))
    content = "import { test } from '@playwright/test';\n\ntest('x', () => {\n  //  two spaces\n});"
    payload["files"][0]["content"] = content

    diff = DiffProposal.model_validate(payload)

    assert diff.files[0].content == content + "\n"


def test_generated_files_must_be_new_specs_under_tests_e2e():
    for path in (
        "tests/components/ui/GeneratedPage.ts",
        "tests/e2e/../../escape.test.ts",
        "/tmp/escape.test.ts",
        "tests/e2e/generated/spec.ts",
    ):
        payload = diff_payload(("TC-1",))
        payload["files"][0]["path"] = path

        with pytest.raises(ValidationError):
            DiffProposal.model_validate(payload)


def test_a_case_cannot_be_generated_in_two_files():
    payload = diff_payload(("TC-1",))
    payload["files"].append(dict(payload["files"][0], path="tests/e2e/generated/other.test.ts"))

    with pytest.raises(ValidationError, match="only one file"):
        DiffProposal.model_validate(payload)


def test_generated_content_cannot_be_blank():
    payload = diff_payload(("TC-1",))
    payload["files"][0]["content"] = "  \n\n"

    with pytest.raises(ValidationError, match="needs content"):
        DiffProposal.model_validate(payload)


def test_execution_passed_must_match_the_run():
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    with pytest.raises(ValidationError, match="passed must reflect"):
        ExecutionResult(
            repo="/tmp/repo",
            command=["npx", "playwright", "test", "tests/e2e/generated/tc-1.test.ts"],
            paths=["tests/e2e/generated/tc-1.test.ts"],
            started_at=now,
            finished_at=now,
            duration_ms=10,
            exit_code=1,
            passed=True,
        )


def failure_finding(**overrides):
    payload = {
        "test": "tests/e2e/generated/tc-1.test.ts",
        "category": "product_bug",
        "summary": "The observed result contradicts the criterion.",
        "evidence": ["Expected: 2"],
    }
    payload.update(overrides)
    return payload


def test_failure_analysis_needs_evidence():
    with pytest.raises(ValidationError, match="at least 1 item"):
        FailureAnalysis.model_validate(
            {"findings": [failure_finding(evidence=[])], "open_questions": []}
        )


def test_failure_analysis_rejects_an_unknown_category():
    with pytest.raises(ValidationError, match="category"):
        FailureAnalysis.model_validate(
            {"findings": [failure_finding(category="flaky")], "open_questions": []}
        )


def test_failure_analysis_allows_one_finding_per_spec():
    with pytest.raises(ValidationError, match="at most one finding per spec path"):
        FailureAnalysis.model_validate(
            {
                "findings": [failure_finding(), failure_finding()],
                "open_questions": [],
            }
        )


def patch_file(**overrides):
    payload = {
        "path": "tests/e2e/generated/tc-1.test.ts",
        "rationale": "The assertion checks the wrong title.",
        "content": "import { test } from '@playwright/test';\ntest('x', () => {});\n",
    }
    payload.update(overrides)
    return payload


def patch_proposal(**overrides):
    payload = {
        "summary": "Fix the assertion.",
        "files": [patch_file()],
        "recommendation": None,
        "open_questions": [],
    }
    payload.update(overrides)
    return payload


def test_patch_proposal_needs_files_or_a_recommendation():
    with pytest.raises(ValidationError, match="exactly one"):
        PatchProposal.model_validate(patch_proposal(files=[]))
    with pytest.raises(ValidationError, match="exactly one"):
        PatchProposal.model_validate(
            patch_proposal(recommendation="Fix the app.")
        )


def test_patch_proposal_rejects_blank_content():
    with pytest.raises(ValidationError, match="cannot be blank"):
        PatchProposal.model_validate(
            patch_proposal(files=[patch_file(content="  \n")])
        )


def test_patch_proposal_rejects_a_path_that_escapes():
    with pytest.raises(ValidationError, match="invalid repository path"):
        PatchProposal.model_validate(
            patch_proposal(files=[patch_file(path="../secret.test.ts")])
        )


def test_patch_proposal_replaces_each_file_once():
    with pytest.raises(ValidationError, match="only once"):
        PatchProposal.model_validate(
            patch_proposal(files=[patch_file(), patch_file()])
        )
