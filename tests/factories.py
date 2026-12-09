from agentic_qa.models import AnalysisOutput, ModelCall, DiffProposal, TestPlan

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


def plan_payload(
    files: tuple[str, ...] = ("tests/components/ui/UiBase.ts",),
    selected: tuple[str, ...] = ("SC-1", "SC-2"),
) -> dict:
    return {
        "cases": [
            {
                "id": f"TC-{index}",
                "scenario_ref": scenario_id,
                "title": f"Case for {scenario_id}",
                "preconditions": ["The user is signed in"],
                "steps": ["Open the page", "Execute the action"],
                "data": {"role": "alergia"},
                "expected": "The expected result is observable",
                "framework_files": [files[index % len(files)]],
                "automation_notes": "Reuse the page object",
            }
            for index, scenario_id in enumerate(selected, start=1)
        ],
        "open_questions": [],
    }


def make_plan(
    files: tuple[str, ...] = ("tests/components/ui/UiBase.ts",),
    selected: tuple[str, ...] = ("SC-1", "SC-2"),
) -> TestPlan:
    return TestPlan.model_validate(plan_payload(files, selected))


def diff_payload(case_ids: tuple[str, ...] = ("TC-1", "TC-2")) -> dict:
    return {
        "files": [
            {
                "path": f"tests/e2e/generated/{case_id.lower()}.test.ts",
                "case_ids": [case_id],
                "content": (
                    "import { test, expect } from '@playwright/test';\n\n"
                    f"test('{case_id}', async ({{ page }}) => {{\n"
                    "  await page.goto('/');\n"
                    "  await expect(page).toHaveTitle(/.+/);\n"
                    "});\n"
                ),
            }
            for case_id in case_ids
        ],
        "open_questions": [],
    }


def make_diff(case_ids: tuple[str, ...] = ("TC-1", "TC-2")) -> DiffProposal:
    return DiffProposal.model_validate(diff_payload(case_ids))
