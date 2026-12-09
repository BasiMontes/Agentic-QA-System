# ADR-0003: Propose a diff, never write to the repository

- Status: Accepted
- Date: 2026-12-09

## Context

Stage 4 generates Playwright spec files that reuse Project A's framework. The
temptation is to let the model write files directly or run a tool with
filesystem access. Both would turn a reviewable proposal into an unreviewed
side effect, and would widen permissions before an apply step exists.

## Decision

1. **The output is a proposal, not a write.** `diff.json` carries the full
   source of each proposed file; `diff.patch` renders the same content as a
   new-file patch. The repository is opened read-only through the same
   `RepoReader` as stage 3, and no method of the workflow writes to it.
2. **New specs only.** A proposed path must match `tests/e2e/**/*.test.ts` and
   must not already exist. The contract rejects undeclared fields and path
   traversal; `RepoReader.validate_new_path` applies the sandbox rules (absolute
   paths, `..`, allowed suffix, symlink escape) and refuses an existing file.
   Missing parent directories are allowed: they are created only if the patch is
   ever applied, and a proposal should not depend on the shape of the tree.
3. **Coverage and imports are checked in code.** Every plan case id appears in
   exactly one proposed file, no unknown id appears, every relative import
   resolves to a file the reader can list, and each file contains a Playwright
   test call. A violation goes back to the model once with the error message.
4. **The gate is the only transition.** `complete_diff` is legal only from
   `test_plan_approved`, writes both artifacts atomically and opens the `diff`
   gate. Approving that gate records a decision; it does not apply anything.
5. **Aliased imports are trusted, relative imports are not.** Project A imports
   framework code through aliases (`@ui/MenuPage`). Those cannot be resolved
   without the TypeScript config, so they are allowed as-is. Relative imports
   are resolvable from the file path, so they are enforced. The limitation is
   recorded here rather than hidden behind a fuzzy check.

## Consequences

- A reviewer reads `diff.patch` or `diff.json` and decides; nothing has touched
  Project A, and `git status` there stays clean.
- Hallucinated paths, overwrites and dangling relative imports fail before the
  gate instead of at apply time.
- The patch is rendered for review and for a future apply step, which will need
  to create parent directories and re-check the gate status.
- Alias-imported helpers can still be invented; the prompt forbids it and
  `open_questions` is the escape hatch, but a TypeScript compile check is the
  real fix and belongs to a later increment.
