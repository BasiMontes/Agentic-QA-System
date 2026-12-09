"""Canned analysis for the offline demo (`qa analyze --fake`).

It matches examples/requirement.md on purpose: the demo proves the pipeline and
the gate, not the model's quality. A live run uses the model API instead.
"""

from __future__ import annotations

import json
import re

DEMO_ANALYSIS = {
    "requirement": {
        "id": "REQ-1",
        "title": "Allergy-safe weekly menu",
        "summary": (
            "The weekly menu excludes the allergens declared in the profile and "
            "respects the selected diet."
        ),
        "acceptance_criteria": [
            {
                "id": "AC-1",
                "text": "Every recipe in the generated menu is free of the declared allergens.",
            },
            {
                "id": "AC-2",
                "text": "Every recipe in the generated menu respects the selected diet.",
            },
            {
                "id": "AC-3",
                "text": "A menu generated twice with the same profile and seed is identical.",
            },
        ],
    },
    "scenarios": {
        "scenarios": [
            {
                "id": "SC-1",
                "title": "Declared allergen is excluded",
                "description": (
                    "Given a profile with one declared allergen, every recipe in the "
                    "generated week is free of it."
                ),
                "requirement_ref": "AC-1",
                "type": "happy_path",
                "risk": "high",
                "rank": 1,
                "rationale": "Core safety promise; a failure can harm a user.",
            },
            {
                "id": "SC-2",
                "title": "Undeclared allergens stay available",
                "description": (
                    "Declaring one allergen does not remove recipes that contain only "
                    "other allergens."
                ),
                "requirement_ref": "AC-1",
                "type": "edge",
                "risk": "medium",
                "rank": 2,
                "rationale": "Over-exclusion empties the menu and looks like a bug.",
            },
            {
                "id": "SC-3",
                "title": "Vegan diet excludes animal products",
                "description": (
                    "Given the vegan diet, no recipe in the menu contains meat, fish, "
                    "egg or dairy."
                ),
                "requirement_ref": "AC-2",
                "type": "happy_path",
                "risk": "high",
                "rank": 3,
                "rationale": "Diet is a hard constraint, not a preference.",
            },
            {
                "id": "SC-4",
                "title": "Allergen added after onboarding",
                "description": (
                    "Adding an allergen after onboarding and regenerating the menu "
                    "removes recipes with that allergen."
                ),
                "requirement_ref": "AC-1",
                "type": "edge",
                "risk": "high",
                "rank": 4,
                "rationale": "Profiles change; stale data is a common defect source.",
            },
            {
                "id": "SC-5",
                "title": "Regeneration is deterministic",
                "description": (
                    "Generating the menu twice with the same profile and seed returns "
                    "the same recipes in the same order."
                ),
                "requirement_ref": "AC-3",
                "type": "happy_path",
                "risk": "low",
                "rank": 5,
                "rationale": "Determinism makes failures reproducible.",
            },
        ],
        "assumptions": [
            {
                "id": "AS-1",
                "statement": "Allergens come from the profile saved during onboarding.",
                "rationale": "The requirement does not name the source of allergens.",
            },
            {
                "id": "AS-2",
                "statement": "Every recipe carries machine-readable allergen tags.",
                "rationale": "AC-1 cannot be verified otherwise.",
            },
        ],
        "ambiguities": [
            {
                "id": "AM-1",
                "question": "Does exclusion apply to traces ('may contain') or only listed ingredients?",
                "impact": "high",
                "blocking": True,
            },
            {
                "id": "AM-2",
                "question": "When a diet and an allergen conflict, which one wins?",
                "impact": "medium",
                "blocking": False,
            },
        ],
    },
}


def demo_analysis_json() -> str:
    return json.dumps(DEMO_ANALYSIS, ensure_ascii=False)


def demo_plan_json(user_prompt: str) -> str:
    """Offline demo plan: one case per selected scenario, citing the first file.

    It parses the two single-line headers the plan prompt always emits, so the
    demo stays valid for any selection without calling a model.
    """
    selected_match = re.search(r"^SELECTED_SCENARIOS: (.+)$", user_prompt, re.MULTILINE)
    files_match = re.search(r"^FRAMEWORK_FILES: (.+)$", user_prompt, re.MULTILINE)
    if not selected_match or not files_match:
        raise ValueError("the plan prompt is missing its scenario or file header")
    selected = [item.strip() for item in selected_match.group(1).split(",")]
    files = [item.strip() for item in files_match.group(1).split(",")]
    cases = [
        {
            "id": f"TC-{index}",
            "scenario_ref": scenario_id,
            "title": f"Offline demo case for {scenario_id}",
            "preconditions": ["The application and its test fixtures are running"],
            "steps": [
                "Open the component cited in framework_files",
                "Execute the scenario through its page object or API component",
                "Observe the result",
            ],
            "data": {},
            "expected": "The behaviour described by the scenario holds",
            "framework_files": [files[0]],
            "automation_notes": "Offline demo output; no model was called.",
        }
        for index, scenario_id in enumerate(selected, start=1)
    ]
    return json.dumps({"cases": cases, "open_questions": []}, ensure_ascii=False)


def demo_diff_json(user_prompt: str) -> str:
    """Offline demo diff: one new spec per plan case, valid Playwright TypeScript.

    It only reads the `TEST_CASES` header, so the demo works for any plan
    without calling a model. The content is deliberately minimal: the real
    prompt asks the model to reuse the repository's page objects.
    """
    cases_match = re.search(r"^TEST_CASES: (.+)$", user_prompt, re.MULTILINE)
    if not cases_match:
        raise ValueError("the diff prompt is missing its TEST_CASES header")
    case_ids = [item.strip() for item in cases_match.group(1).split(",")]
    files = [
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
    ]
    return json.dumps({"files": files, "open_questions": []}, ensure_ascii=False)

