# ADR-0007: Propose a patch behind a gate, never write it

- Status: Accepted
- Date: 2026-12-10

## Context

Stage 7 explains a failure with an approved diagnosis. The next useful step is a
remediation, but the pipeline runs against Project A, a repository of tests, page
objects and schemas with no application code. A model asked for a fix could
invent an application file, rewrite unrelated specs or hand back a diff that
does not apply. None of that should reach disk unreviewed.

## Decision

1. **The patch is a proposal, not a write.** Stage 8 writes only run artifacts:
   `patch.json`, `patch.diff` and `repo_context_patch.json`. The repository is
   opened read-only, exactly as in the plan and diff stages. Applying a patch is
   a human decision outside this increment.
2. **The model returns whole files; code computes the diff.** A model-provided
   hunk can claim context that does not exist. Each proposed file carries its
   complete new content, and code renders the unified diff against the current
   content with `difflib`. The result is reproducible from the artifact.
3. **Every proposal records its base.** Each file stores the SHA-256 of the
   content it would replace. A reviewer can see whether the proposal is still
   current, and a later apply stage can refuse a changed base.
4. **Only files read whole are patchable.** The stage reads the framework
   bundle and every applied spec. A file truncated by the character budget is
   context, not a target: the model cannot safely replace content it has not
   seen. `PATCHABLE_FILES` states the boundary in the prompt.
5. **Preflight repeats the execute check.** The repository root must be the one
   recorded in `apply.json`, and every applied file must still match its hash.
   A patch proposed against code that changed after execution would describe a
   repository that no longer exists, so the stage refuses instead.
6. **A recommendation is a valid outcome.** When the diagnosis is a product
   bug, an environment problem or an ambiguous requirement, no patch belongs in
   this repository. The contract requires exactly one of `files` and
   `recommendation`, and the prompt states that this repository contains tests,
   not application code. An invented application patch would be fiction.
7. **Mechanical checks on every patched file.** The content must differ from the
   current file. A patched spec must keep a Playwright test call, and every
   relative import must resolve against the repository. A patch that breaks the
   suite before it runs is rejected and retried once with the error.
8. **A gate and a deterministic close-out.** The run stops at
   `awaiting_patch_approval` and ends `patch_approved` or `patch_rejected`.
   `qa report` then writes `report.md` from the artifacts, with no model call.
   It works for a passed run, an approved or rejected diagnosis, and an approved
   or rejected patch: the report records the decision, it does not overrule it.

## Consequences

- No stage writes to Project A. A reviewer applies a patch manually, if at all.
- The diff is always consistent with the recorded content and base hash.
- A proposal can still be wrong about the cause; the gate is the control, not
  the model's confidence.
- When the diagnosis points at the application, the workflow produces a written
  recommendation instead of a fake code change.
- One model call plus at most one retry; the offline demo and the tests spend
  nothing.
- Applying an approved patch and re-running the suite remain out of scope.
