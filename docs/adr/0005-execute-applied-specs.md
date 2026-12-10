# ADR-0005: Execute the applied specs as a fixed command

- Status: Accepted
- Date: 2026-12-10

## Context

Stage 5 leaves the repository `applied`: the approved specs exist on disk and
`apply.json` proves what was written. The next question the workflow must answer
is whether those specs pass. That is a fact about the repository, not a creative
decision, so a model has nothing to contribute here.

The alternative — asking a model to choose a command or interpret the result —
would make the outcome non-deterministic, unverifiable and billable. The stage
that follows execution (failure analysis) can use a model later, but it needs a
trustworthy record of what actually ran first.

## Decision

1. **A fixed command, no model.** Execute runs exactly
   `npx playwright test <applied paths>`, with the paths taken from
   `apply.json`. There is no model call, no prompt and no token accounting.
   `execute.py` imports no LLM client.
2. **`applied` is the permission.** `complete_execution` only accepts a run in
   that state. A run that did not apply cannot be executed.
3. **The result must belong to what the workflow wrote.** Before running, the
   stage checks that the repository root equals the root recorded in
   `apply.json` and that every applied file still matches its recorded SHA-256.
   A missing or changed file, or a different repository, refuses the run: a
   green result for code this workflow did not write is worse than no result.
4. **A test failure is data, not a crash.** Exit code `0` means `passed: true`;
   any other exit code is a recorded `passed: false`. The run still ends
   `executed` with `execution.json`, because the artifact is the deliverable.
   Only an execution that cannot start (for example `npx` missing, an `OSError`
   from the runner) marks the run `failed` and leaves it without a result.
5. **Timeouts are recorded, not hidden.** The runner kills the process at
   `--timeout` seconds (default 900) and records exit code `124` with
   `timed_out: true`. The distinction between "tests failed", "timed out" and
   "never started" survives into the artifact.
6. **The runner is injectable.** `execute_applied` takes a `CommandRunner`
   protocol; the CLI uses `SubprocessRunner`. Tests substitute a fake, so the
   suite never shells out to `npx` and never needs a browser.
7. **Capture everything.** `execution.json` holds the repository, argv, paths,
   start and finish timestamps, duration, exit code, timeout flag and verdict.
   Full stdout and stderr go to `execution_stdout.txt` and
   `execution_stderr.txt`; truncating them would destroy the evidence the next
   stage needs.

## Consequences

- Execution is reproducible given the same repository and environment, and it
  costs nothing: no API key is involved.
- The workflow now depends on the ambient `npx`/Playwright installation. Node
  version, Playwright version and browser availability are not pinned by Project
  B; a missing browser is a recorded failure, not a preflight error.
- A suite that mutates the repository while running is not rechecked after the
  fact; the hash check happens before execution only.
- Failure analysis, test review and patch proposals remain later increments.
  This decision stops at an honest, auditable record of a test run.
