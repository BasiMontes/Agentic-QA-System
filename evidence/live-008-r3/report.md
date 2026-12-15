# Run live-008-r3

- Status: `executed`
- Stage: `execute`
- Created: 2026-12-14T14:35:33.204944+00:00
- Updated: 2026-12-14T14:36:35.194699+00:00
- Model calls: 3 (64767 tokens, $0.000000, 13359 ms)

## Requirement

**REQ-1 — Allergy-safe weekly menu**

As a person with food restrictions, I want my weekly menu to exclude the allergens I declare and respect my diet, so that I can cook it without checking every recipe.

### Acceptance criteria

- **AC-1**: Every recipe in the generated menu is free of the allergens declared in the profile.
- **AC-2**: Every recipe in the generated menu respects the selected diet.
- **AC-3**: A menu generated twice with the same profile and seed is identical.

## Scenarios selected

Decided by live-evidence.

- **SC-1**: Verify allergen exclusion (happy_path)
- **SC-2**: Verify diet compliance (happy_path)

## Test plan

- **TC-1** [SC-1] Verify allergen exclusion in generated menu — tests/components/api/ProfilesApi.ts, tests/components/api/MealPlansApi.ts, tests/components/api/RecipesApi.ts
- **TC-2** [SC-2] Verify diet compliance in generated menu — tests/components/api/ProfilesApi.ts, tests/components/api/MealPlansApi.ts, tests/components/api/RecipesApi.ts
- **TC-3** [SC-1] Verify menu generation idempotency — tests/components/api/MealPlansApi.ts
- Open question: Does the MealPlansApi support passing a specific seed for deterministic generation as required by AC-3?
- Open question: Is there a specific API method to verify diet compliance beyond checking individual recipe attributes?

## Proposed specs

- `tests/e2e/menu-safety/allergen-compliance.test.ts` — cases TC-1
- `tests/e2e/menu-safety/diet-compliance.test.ts` — cases TC-2
- `tests/e2e/menu-safety/menu-idempotency.test.ts` — cases TC-3

## Applied files

Repository: `<repo>`

- `tests/e2e/menu-safety/allergen-compliance.test.ts` (844 bytes, sha256 `bfe97bf7f409…`)
- `tests/e2e/menu-safety/diet-compliance.test.ts` (819 bytes, sha256 `a318cf4cf6fa…`)
- `tests/e2e/menu-safety/menu-idempotency.test.ts` (768 bytes, sha256 `6dc13fa7ed3b…`)

## Execution

- Verdict: **passed**
- Exit code: 0
- Timed out: False
- Duration: 4942 ms
- Repository: `<repo>`
- Command: `npx playwright test tests/e2e/menu-safety/allergen-compliance.test.ts tests/e2e/menu-safety/diet-compliance.test.ts tests/e2e/menu-safety/menu-idempotency.test.ts`
- Spec: `tests/e2e/menu-safety/allergen-compliance.test.ts`
- Spec: `tests/e2e/menu-safety/diet-compliance.test.ts`
- Spec: `tests/e2e/menu-safety/menu-idempotency.test.ts`

## Outcome

The execution passed; no diagnosis or patch was needed.

## Gates

- `scope`: **approved** by live-evidence
  - Note: Allergens and diet are read from the local profile at runtime; the supported set is the one the profile API returns. Seed is fixed by the week fixture.
- `test_plan`: **approved** by live-evidence
- `diff`: **approved** by live-evidence

## Artifacts

- `analysis.json`
- `apply.json`
- `decisions.json`
- `diff.json`
- `diff.patch`
- `execution.json`
- `execution_stderr.txt`
- `execution_stdout.txt`
- `plan.json`
- `repo_context.json`
- `repo_context_diff.json`
- `requirement.md`
- `run.json`
- `selection.json`
