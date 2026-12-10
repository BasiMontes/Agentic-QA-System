# ADR-0006: Diagnose only a failed run, with quoted evidence

- Status: Accepted
- Date: 2026-12-10

## Context

Stage 6 records whether the applied specs passed, but a red suite is only a
signal. Before proposing a patch the workflow must explain the failure: is the
application wrong, is the spec wrong, is the environment broken, or does the
requirement not decide the expected behaviour? A free-text answer would be
unverifiable, and a confident wrong diagnosis would send the next stage after
the wrong fix.

## Decision

1. **Only a failed execution can be diagnosed.** The stage requires `executed`
   with `passed: false`. A passing run is complete; asking a model to explain a
   success would invent a problem. A timeout qualifies as a failure.
2. **The categories are a closed set.** `product_bug`, `test_defect`,
   `environment`, `ambiguous_requirement`. A free-form label would make the
   diagnosis impossible to group or review.
3. **Evidence is quoted, and code checks it.** Every `evidence` line must appear
   verbatim in the run artifacts: the requirement, the rendered plan, the
   proposed specs or the captured logs. Comparison ignores indentation and
   blank lines, not words. A paraphrase or an invented line rejects the reply.
4. **One finding per spec path.** The execution artifact knows paths, not
   individual test names. Allowing several findings for one file would multiply
   entries without adding verifiable detail; multiple failures with the same
   cause fold into one finding. Coverage is not required: specs that passed
   need no finding.
5. **No repository access.** The stage reads only artifacts the run already
   owns. The diagnosis still works if the repository copy is gone, and it cannot
   be influenced by code changing after execution.
6. **Bounded prompt, complete validation.** The prompt keeps the tail of each
   log (the summary and stack traces live there) up to 20,000 characters.
   Evidence is validated against the full artifacts, so a quote from a truncated
   head is still accepted if the model could know it, but nothing is silently
   lost from the record.
7. **A proposal behind a gate.** The diagnosis stops at
   `awaiting_failure_analysis_approval`. It does not patch, write or re-run
   anything. Stage 8 will consume an approved diagnosis.

## Consequences

- A diagnosis cannot cite an error that never happened.
- When logs are empty (early tooling failure or timeout), the model can still
  ground the finding in the requirement or the spec, and the category will
  usually be `environment` or `ambiguous_requirement`.
- A disagreement about the category is a human rejection with a note, not a
  silent assumption by the model.
- The stage costs one model call plus at most one retry; the offline demo and
  the tests use a fake client and spend nothing.
- Patch proposals and the final report remain later increments; this decision
  stops at an approved explanation of the failure.
