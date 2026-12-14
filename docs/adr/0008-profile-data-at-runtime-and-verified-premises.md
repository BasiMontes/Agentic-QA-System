# ADR-0008: Read profile data at runtime, and verify premises before product_bug

- Status: Accepted
- Date: 2026-12-14

## Context

The live-008 run generated a menu test for the `alergia` persona with
`declaredAllergens = ['cacahuete', 'gluten']` written by hand. The person
declares `huevo`; the two literals did not appear in the requirement, the plan
or the repository context. They came from the model. The test then failed
against a correct menu, and the diagnosis called it a `product_bug` with an
invented premise, because the only source of the allergens was the test itself.

Two separate failures need separate controls:

1. The generator must not invent per-person data. It must read it at runtime
   from the profile API the product already exposes.
2. The diagnosis must not promote a datum that only exists in the generated
   test (or in the workflow's own plan) to a verified premise of a product bug.

## Decision

### Generator: profile data is runtime data

- `ProfilesApi.ts` and `profiles.types.ts` are priority files in the repository
  bundle, so the generator sees the API that reads a profile.
- The plan may not put allergen literals in `case.data`. It says the value is
  read from the profile at runtime.
- The diff prompt requires a runtime read (for example
  `api.profiles.getOwnProfile()`), and `hardcoded_allergens()` rejects a
  profile-like array of known allergen literals in a proposed spec. A runtime
  read such as `const declaredAllergens = profile.alergenos` is accepted.
- If the framework cannot read the profile, the spec omits the assertion and
  records the gap in `open_questions`; it never fills the gap with a guess.

### Diagnosis: a product_bug needs independent premises

- `FailureFinding.premises` lists the input data the test assumes (allergens,
  diet, role, seed) with a `claim`, a `source` and `verified`.
- Only the requirement is available to this stage as a source the generated
  spec did not write. Profile and database values are not fetched yet, and
  execution logs repeat the test's own assertion, so neither can verify an
  input premise. Extend the source set when the stage actually receives that
  data.
- A premise that names an allergen literal absent from the requirement is
  rejected, and so is a `product_bug` whose generated spec contains such a
  literal: the value exists only because the test wrote it.
- A `product_bug` with no premises, an unverified premise, or a premise from
  the spec, the plan or the execution fails validation and is retried once.
- If a premise is unverified, the model must use `test_defect` or
  `ambiguous_requirement` and name the invented premise in `open_questions`.
- The diagnosis prompt receives the truncated-context list from the diff
  stage. A non-empty list must be named in `open_questions`, so a cause that
  depends on unread content is not asserted.

## Consequences

- The same persona can change its allergens without regenerating the test: the
  spec reads the profile at runtime.
- A test that hardcodes profile data is rejected before a human reviews it.
- A product_bug diagnosis has an auditable chain from claim to source.
- The diagnosis can still be wrong; the human gate remains the control.
- The bundle budget grows to 100k characters so both the profile API and the
  meal-plan API fit. The prompt cost is bounded and the free tier still applies.
