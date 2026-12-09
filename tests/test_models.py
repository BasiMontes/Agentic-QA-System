import pytest
from pydantic import ValidationError

from agentic_qa.models import AnalysisOutput, GateDecision, Requirement

VALID = {
    "requirement": {
        "id": "REQ-1",
        "title": "Allergy-safe weekly menu",
        "summary": "A weekly menu excludes declared allergens.",
        "acceptance_criteria": [
            {"id": "AC-1", "text": "The menu excludes every declared allergen."},
            {"id": "AC-2", "text": "The menu respects the selected diet."},
        ],
    },
    "scenarios": {
        "scenarios": [
            {
                "id": "SC-1",
                "title": "Menu excludes a declared allergen",
                "description": "Given a declared allergen, the generated menu has no recipe with it.",
                "requirement_ref": "AC-1",
                "type": "happy_path",
                "risk": "high",
                "rank": 1,
                "rationale": "Core promise of the feature.",
            },
            {
                "id": "SC-2",
                "title": "Menu ignores an undeclared allergen",
                "description": "Declaring one allergen does not exclude the others.",
                "requirement_ref": "AC-1",
                "type": "error",
                "risk": "medium",
                "rank": 2,
                "rationale": "Over-exclusion breaks the menu.",
            },
        ],
        "assumptions": [
            {
                "id": "AS-1",
                "statement": "Allergens come from the user profile.",
                "rationale": "The requirement does not name the source.",
            }
        ],
        "ambiguities": [
            {
                "id": "AM-1",
                "question": "Does exclusion apply to trace amounts?",
                "impact": "high",
                "blocking": True,
            }
        ],
    },
}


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
