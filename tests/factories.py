from agentic_qa.models import AnalysisOutput, ModelCall

ANALYSIS_PAYLOAD = {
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


def analysis_output() -> AnalysisOutput:
    return AnalysisOutput.model_validate(ANALYSIS_PAYLOAD)


def model_calls() -> list[ModelCall]:
    return [
        ModelCall(
            provider="fake",
            model="fake-model",
            prompt_tokens=100,
            completion_tokens=50,
            cost_usd=0.001,
            latency_ms=12,
        )
    ]
