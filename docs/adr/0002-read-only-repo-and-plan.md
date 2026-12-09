# ADR-0002: Read-only repository access and a plan that cites only what it read

- Status: Accepted
- Date: 2026-12-09

## Context

Stage 3 proposes test cases that reuse Project A's framework. It needs
repository context, but the whole repository does not fit in a prompt and the
model must not be trusted to invent files or selectors. The brief also fixes
MCP as the tool transport, which invites exposing shell or filesystem tools
directly to the model.

## Decision

1. **A reader, not a shell.** `RepoReader` exposes only `files()`, `read()` and
   `framework_context()`. It has no write API. Paths resolve against the root
   and are rejected if they escape it, including through symlinks. Suffixes are
   allowlisted and dependency/output directories are pruned.
2. **Bounded context, not the repository.** `framework_context()` builds a
   deterministic bundle: project config first, then KATA components, then a
   limited sample of existing specs. Per-file truncation and a total character
   budget keep the prompt small. The bundle actually read is written to
   `repo_context.json` so the run can be audited.
3. **The plan cites only what was read.** Every `framework_files` entry must be
   a path from the bundle. Every selected scenario must have a case, and no
   unselected scenario may appear. Both checks run in Python after parsing.
4. **Selection is a human artifact.** `qa select` writes `selection.json` only
   after the scope gate is approved. Stage 3 consumes that artifact; it does
   not decide which scenarios matter.
5. **MCP is a transport, not the boundary.** The permission boundary lives in
   the reader. Exposing the same reader over MCP later is mechanical; giving
   the model a generic filesystem or shell tool now would widen permissions
   before the review gate exists.

## Consequences

- The model can only describe a plan in terms of files that exist, which keeps
  hallucinated page objects out of the artifact.
- Context cost is bounded and recorded, and truncation is visible.
- The bundle is KATA-shaped (components and specs under `tests/`). A different
  framework needs a profile that changes the priority list, not a new reader.
- Coverage and citation checks add one model retry when a plan violates them;
  the raw output is kept if the retry also fails.
- Exposing the reader over MCP remains a later step; the adapter contract is
  already the permission boundary that an MCP server would wrap.
