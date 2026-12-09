# ADR-0004: Apply only what the diff gate approved

- Status: Accepted
- Date: 2026-12-09

## Context

Stage 4 ends with `diff_approved`, but until now nothing could write the
proposal into Project A. The next step needs to write files, which is the first
operation in the workflow that mutates the repository. A model must not decide
what gets written at this point: the reviewer already decided.

## Decision

1. **The approved artifact is the source of truth.** `qa apply` reads
   `diff.json` and writes exactly that content. No model call is made, and no
   regeneration happens between approval and write.
2. **`diff_approved` is the permission.** `complete_apply` only accepts a run in
   that state. A pending, rejected or already applied diff cannot be applied
   again.
3. **Same repository, checked cheaply.** `apply.json` records the absolute
   repository root, but the check does not depend on it. Apply requires every
   file listed in `repo_context_diff.json` to still exist under the target root;
   otherwise the run is refused as a different or changed repository.
4. **Preflight before the first write.** Every proposed path goes through
   `RepoReader.validate_new_path` again (absolute path, `..`, suffix, symlink
   escape, existing file), so a conflict aborts the whole apply before anything
   is touched. Targets are always new files under `tests/e2e/**/*.test.ts`.
5. **Atomic per file, rolled back per run.** Each file is written to a temporary
   sibling and moved into place with `os.replace`. If any write fails, the files
   already created in this run are deleted and the run stays `diff_approved`.
   Empty parent directories created by a failed run may remain; they carry no
   content and are harmless.
6. **Proof, not trust.** `apply.json` stores the repository root, path, byte size
   and SHA-256 of every applied file. The artifact is the audit trail for the
   next stage, which will execute the specs.

## Consequences

- Approving a diff and applying it are separate human actions with an artifact
  between them.
- The repository can change between diff and apply; the context check catches
  deletion of the files the proposal was built from, but not unrelated edits.
- Applying is idempotent only in the sense that a second attempt is refused: a
  successful run no longer has the state that permits it.
- Execution, result capture and failure analysis remain later increments; this
  decision stops at a verified write.
