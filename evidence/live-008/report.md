# Run live-008

- Status: `failure_analysis_approved`
- Stage: `diagnose`
- Created: 2026-12-11T09:51:01.957221+00:00
- Updated: 2026-12-14T14:41:28.007445+00:00
- Model calls: 11 (92236 tokens, $0.000000, 227888 ms)

## Requirement

**REQ-1 — Allergy-safe weekly menu**

Generate a weekly menu that excludes user-declared allergens, adheres to the selected diet, and produces deterministic results when provided with the same profile and seed.

### Acceptance criteria

- **AC-1**: Every recipe in the generated menu is free of the allergens declared in the profile.
- **AC-2**: Every recipe in the generated menu respects the selected diet.
- **AC-3**: A menu generated twice with the same profile and seed is identical.

## Scenarios selected

Decided by live-evidence.

- **SC-1**: Verify declared allergens are completely excluded from all recipes in generated menu (happy_path)
- **SC-2**: Verify generated menu recipes strictly respect selected diet (happy_path)

## Test plan

- **TC-101** [SC-1] Verify declared allergens are completely excluded from all recipes in generated menu — tests/components/api/MealPlansApi.ts, tests/components/ApiFixture.ts, tests/components/TestFixture.ts
- **TC-102** [SC-2] Verify generated menu recipes strictly respect selected diet — tests/components/api/MealPlansApi.ts, tests/components/ApiFixture.ts, tests/components/TestFixture.ts
- Open question: ProfilesApi.ts is omitted from FRAMEWORK_FILES; how should test profiles be dynamically updated with custom allergens or diet preferences prior to calling MealPlansApi?

## Proposed specs

- `tests/e2e/menu-safety/menuSafety.test.ts` — cases TC-101, TC-102

## Applied files

Repository: `<repo>`

- `tests/e2e/menu-safety/menuSafety.test.ts` (2363 bytes, sha256 `1d7ed225e44f…`)

## Execution

- Verdict: **failed**
- Exit code: 1
- Timed out: False
- Duration: 7000 ms
- Repository: `<repo>`
- Command: `npx playwright test tests/e2e/menu-safety/menuSafety.test.ts`
- Spec: `tests/e2e/menu-safety/menuSafety.test.ts`

## Diagnosis

### `tests/e2e/menu-safety/menuSafety.test.ts` — test_defect

The test assumes specific allergens ('cacahuete', 'gluten') are declared in the user profile, but these values are not defined in the requirement.

> const declaredAllergens = ['cacahuete', 'gluten'];
> expect(received).not.toContain(expected) // indexOf
> Expected value: not "gluten"
> Received array:     ["gluten"]

- Open question: tests/components/api/MealPlansApi.ts

## Gates

- `scope`: **approved** by live-evidence
  - Note: Evidence run: spec with explicit roles, real stack, green execution target
- `test_plan`: **approved** by live-evidence
- `diff`: **approved** by live-evidence
- `failure_analysis`: **approved** by live-evidence
  - Note: Re-diagnosed after the ANSI fix and the premise contract: the invented allergens cacahuete/gluten live only in the generated spec. FRESCO-1406.

## Artifacts

- `analysis.json`
- `apply.json`
- `decisions.json`
- `diff.json`
- `diff.patch`
- `execution.json`
- `execution_stderr.txt`
- `execution_stdout.txt`
- `failure_analysis.json`
- `plan.json`
- `raw_model_output_diagnosis.txt`
- `repo_context.json`
- `repo_context_diff.json`
- `requirement.md`
- `run.json`
- `selection.json`
