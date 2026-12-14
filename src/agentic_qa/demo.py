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


def demo_diagnosis_json(user_prompt: str) -> str:
    """Offline demo diagnosis: one finding citing a real log line.

    It reads the `APPLIED_SPECS` header and the stderr block (falling back to
    stdout and then the requirement), so the evidence always exists in the run
    artifacts.
    """
    specs_match = re.search(r"^APPLIED_SPECS: (.+)$", user_prompt, re.MULTILINE)
    if not specs_match:
        raise ValueError("the diagnosis prompt is missing its APPLIED_SPECS header")
    specs = [item.strip() for item in specs_match.group(1).split(",")]

    stderr_match = re.search(
        r"^--- STDERR ---\n(.*)\Z", user_prompt, re.MULTILINE | re.DOTALL
    )
    stdout_match = re.search(
        r"^--- STDOUT ---\n(.*?)\n--- STDERR ---",
        user_prompt,
        re.MULTILINE | re.DOTALL,
    )
    requirement_match = re.search(
        r"^REQUIREMENT \(data\):\n(.*?)\n\nPLAN \(data\):",
        user_prompt,
        re.MULTILINE | re.DOTALL,
    )
    candidates: list[str] = []
    for block in (stderr_match, stdout_match, requirement_match):
        if block:
            candidates.extend(
                line.strip()
                for line in block.group(1).splitlines()
                if line.strip() and not line.strip().startswith("[first ")
            )
    if not candidates:
        raise ValueError("the diagnosis prompt has no line to cite")

    return json.dumps(
        {
            "findings": [
                {
                    "test": specs[0],
                    "category": "product_bug",
                    "summary": (
                        "Offline demo diagnosis: the observed result contradicts "
                        "the expected result."
                    ),
                    "evidence": [candidates[0]],
                    "premises": [
                        {
                            "claim": "The requirement states the expected result.",
                            "source": "requirement",
                            "verified": True,
                        }
                    ],
                }
            ],
            "open_questions": [],
        },
        ensure_ascii=False,
    )


def demo_patch_json(user_prompt: str) -> str:
    """Offline demo patch: replace an applied spec with a valid variant.

    It only reads the `APPLIED_SPECS` and `PATCHABLE_FILES` headers, so the
    demo makes no claim about the real cause; it proves the patch artifact and
    the gate.
    """
    applied_match = re.search(r"^APPLIED_SPECS: (.+)$", user_prompt, re.MULTILINE)
    patchable_match = re.search(
        r"^PATCHABLE_FILES: (.+)$", user_prompt, re.MULTILINE
    )
    if not patchable_match:
        raise ValueError("the patch prompt is missing its PATCHABLE_FILES header")
    patchable = {
        item.strip()
        for item in patchable_match.group(1).split(",")
        if item.strip()
    }
    applied = (
        [
            item.strip()
            for item in applied_match.group(1).split(",")
            if item.strip()
        ]
        if applied_match
        else []
    )
    target = next(
        (
            path
            for path in [*applied, *sorted(patchable)]
            if path in patchable and path.endswith(".test.ts")
        ),
        None,
    )
    if target is None:
        return json.dumps(
            {
                "summary": "Offline demo: no patchable spec in this repository.",
                "files": [],
                "recommendation": (
                    "Review the repository manually; no model was called."
                ),
                "open_questions": [],
            },
            ensure_ascii=False,
        )

    content = (
        "import { test, expect } from '@playwright/test';\n\n"
        "test('offline demo patch', async ({ page }) => {\n"
        "  await page.goto('/');\n"
        "  await expect(page).toHaveTitle(/.+/);\n"
        "});\n"
    )
    return json.dumps(
        {
            "summary": (
                "Offline demo patch: replace an applied spec with an equivalent "
                "variant to prove the patch artifact."
            ),
            "files": [
                {
                    "path": target,
                    "rationale": "Offline demo; no model was called.",
                    "content": content,
                }
            ],
            "recommendation": None,
            "open_questions": [],
        },
        ensure_ascii=False,
    )

