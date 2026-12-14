# Agentic QA System

Increments 1–7 of Project B: a gated workflow from a requirement to a diagnosed
Playwright failure, a reviewed patch and a final report. Typed contracts,
artifacts on disk and a human gate at every decision.

This is not a chatbot that writes tests. It is a workflow: each stage has a
typed input, a typed output and a stop condition.

## What works

### Stage 1 — requirement to scenario list

`qa analyze` reads a Markdown requirement with acceptance criteria and writes a
run directory:

| File | Content |
|---|---|
| `requirement.md` | immutable copy of the input |
| `analysis.json` | requirement, acceptance criteria, ranked scenarios, assumptions and ambiguities |
| `decisions.json` | gate decisions with author, timestamp and note |
| `run.json` | status, model calls, tokens, cost and latency per call |
| `raw_model_output.txt` | only when the model reply never validated |

Every scenario references an acceptance criterion that exists in the same
artifact. The run stops at `awaiting_scope_approval`.

### Stage 2 — scenario selection (human)

`qa select` records which scenarios are worth automating. It only works after
the scope gate is approved, and it rejects ids that do not exist in the run.
The selection is an artifact (`selection.json`), not a chat message.

### Stage 3 — test plan that reuses Project A

`qa plan` reads a bounded, read-only bundle of the repository under test
(config, KATA components, existing specs) and proposes test cases:

| File | Content |
|---|---|
| `repo_context.json` | the exact files the model was allowed to read |
| `plan.json` | cases with preconditions, steps, data, expected result and cited framework files |
| `raw_model_output_plan.txt` | only when the plan never validated |

Two rules are checked in code:

- Every selected scenario has at least one case, and no unselected scenario is referenced.
- Every `framework_files` path was actually read by the sandboxed reader.

The run stops at `awaiting_test_plan_approval`. No code is generated and
nothing is written to Project A at this stage.

### Stage 4 — Playwright diff for the approved plan

`qa generate` turns an approved test plan into new spec files that reuse the
repository's page objects. The proposal is an artifact, not a write:

| File | Content |
|---|---|
| `diff.json` | proposed files with path, covered case ids and full TypeScript source |
| `diff.patch` | the same proposal as a new-file patch, ready to read or apply |
| `repo_context_diff.json` | the exact files the model was allowed to read at this stage |
| `raw_model_output_diff.txt` | only when the diff never validated |

Checked in code:

- Every test case appears in exactly one proposed file, and no unknown case id appears.
- Every path is a new `tests/e2e/**/*.test.ts`; an existing file is refused.
- Every relative import resolves to a file the reader can see.
- Every file contains a Playwright test call.

The run stops at `awaiting_diff_approval`. Approving the gate records the
decision; applying the patch is stage 5.

### Stage 5 — apply the approved diff

`qa apply` writes the approved files into the repository under test. It is
deterministic: no model is called, and the content is exactly what the reviewer
approved.

| File | Content |
|---|---|
| `apply.json` | repository root, applied paths, sizes and SHA-256 of each file |

Safety rules:

- The run must be `diff_approved`; a pending or rejected diff cannot be applied.
- The repository must still contain every file the diff stage read, otherwise
  the apply is refused as a different repository.
- Every path is re-validated with the reader's sandbox and every target must be
  new. Preflight runs before the first write.
- Files are written atomically. If a write fails, the files already created are
  removed and the run stays `diff_approved`.

The run ends at `applied`. Stage 6 executes the new specs.

### Stage 6 — execute the applied specs

`qa execute` runs `npx playwright test` with exactly the applied paths. No model
is called: the command is fixed and the result is data.

| File | Content |
|---|---|
| `execution.json` | repository, command, paths, start/end, duration, exit code, timeout flag and verdict |
| `execution_stdout.txt` | full standard output |
| `execution_stderr.txt` | full standard error |

Before running, the stage re-checks that the repository root is the one in
`apply.json` and that every applied file still matches its recorded SHA-256. It
refuses to run a changed file or a different repository.

A failing test suite is a recorded result, not a pipeline crash: the run ends
`executed` with `passed: false`. A timeout is recorded with exit code 124. Only
an execution that cannot start fails the run. A failed run is the input to
stage 7.

### Stage 7 — diagnose the failure

`qa diagnose` reads the failed `execution.json`, its logs, the requirement, the
approved plan and the proposed specs. The model proposes one finding per
executed spec: a category, a summary and quoted evidence. It proposes no patch.

| File | Content |
|---|---|
| `failure_analysis.json` | findings with category, summary and quoted evidence |
| `raw_model_output_diagnosis.txt` | last raw reply when validation fails twice |

The categories are closed: `product_bug`, `test_defect`, `environment` and
`ambiguous_requirement`. Code enforces the contract: a finding must target an
executed spec, and every evidence line must appear verbatim in the requirement,
the plan, the specs or the logs. A passing execution cannot be diagnosed.

The run ends at `failure_analysis_approved` or `failure_analysis_rejected`.
A rejected diagnosis ends the pipeline: there is nothing to patch from a
diagnosis the reviewer did not accept.

### Stage 8 — propose a patch

`qa patch` reads the approved diagnosis, the requirement, the plan, the applied
specs and the logs. The model returns whole files, never a diff: code renders the
unified diff and records the base SHA-256 of every file it would replace. It
never writes the repository.

The preflight repeats the execute check: the repository root must be the one in
`apply.json` and every applied file must still match its hash. A patch may only
target a file the stage read whole; a truncated file is context, not a target. A
patched spec must keep a Playwright test call and resolve every relative import.

When the cause belongs to the application, the environment or the requirement,
the model returns a `recommendation` and no files. This repository contains
tests, not application code, so guessing an application patch would be fiction.

| File | Content |
|---|---|
| `patch.json` | summary, files with rationale, full content and base hash, or a recommendation |
| `patch.diff` | unified diff computed by code against the current content |
| `repo_context_patch.json` | files read, truncated files and total characters |
| `raw_model_output_patch.txt` | last raw reply when validation fails twice |

The run ends at `patch_approved` or `patch_rejected`.

### Close the run — report

`qa report` writes `report.md`: requirement and acceptance criteria, selected
scenarios, plan, proposed specs, applied files, execution, diagnosis, patch or
recommendation, gate decisions and the artifact list. No model is called.

It also works for a run that passed, and for a rejected diagnosis or patch: the
report records what happened and why the pipeline stopped.

## Quickstart

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync

# Offline demo: canned analysis, plan and diff, no API key needed
uv run qa analyze examples/requirement.md --fake --run-id demo-001
uv run qa approve demo-001 --gate scope --by your-name --note "traces included"
uv run qa select demo-001 --scenarios SC-1,SC-3 --by your-name
uv run qa plan demo-001 --repo ~/fresco-qa --fake
uv run qa approve demo-001 --gate test_plan --by your-name
uv run qa generate demo-001 --repo ~/fresco-qa --fake
uv run qa status demo-001
uv run qa approve demo-001 --gate diff --by your-name
# apply writes files: point it at a scratch copy, not at the real repository
uv run qa apply demo-001 --repo /tmp/fresco-qa-copy
# execute the applied specs; no model is called
uv run qa execute demo-001 --repo /tmp/fresco-qa-copy
# if the suite fails, diagnose it with the offline demo
uv run qa diagnose demo-001 --fake
uv run qa approve demo-001 --gate failure_analysis --by your-name
# propose a patch against the same scratch copy; nothing is written
uv run qa patch demo-001 --repo /tmp/fresco-qa-copy --fake
uv run qa approve demo-001 --gate patch --by your-name
uv run qa report demo-001
```

Live run against a model API:

```bash
cp .env.example .env   # set QA_MODEL_API_KEY, QA_MODEL_NAME, QA_MODEL_BASE_URL
uv run qa analyze examples/requirement.md
```

Any OpenAI-compatible endpoint works: OpenAI, Gemini, DeepSeek, OpenRouter,
Groq, Ollama. Swapping providers is a base URL and a model name. `QA_REPO_PATH`
can replace `--repo` for the plan and generate stages. `QA_MODEL_TIMEOUT` sets
the seconds to wait for one reply (default 90); raise it when a large repository
bundle makes the model slower.

## Contract rules

- Unknown fields are rejected, not ignored.
- A scenario that references an unknown acceptance criterion rejects the whole reply.
- Scenario ids are unique; ranks are unique and contiguous from 1.
- The test plan must cover every selected scenario and cite only files that were read.
- The plan must not invent per-person profile data: allergen literals in
  `case.data` are rejected. The value is read from the profile at runtime.
- The diff must cover every plan case exactly once, create only new specs under
  `tests/e2e`, resolve every relative import and contain a Playwright test call.
  A profile-like array of known allergen literals is rejected; the spec reads
  `api.profiles.getOwnProfile()` (or the repository's equivalent) instead.
- Apply requires `diff_approved`, a repository that still matches the diff
  stage's context, and new target paths only; a failed write is rolled back.
- Execute requires `applied`, the same repository root recorded in `apply.json`,
  and unchanged SHA-256 for every applied file. The command is fixed:
  `npx playwright test` with exactly those paths.
- Diagnose requires a failed `executed` run. A finding must target an executed
  spec and quote evidence that exists verbatim in the requirement, plan, specs
  or logs; the category is one of the four closed values.
- A `product_bug` diagnosis must list its premises (the input data the test
  assumes) and every premise must be verified by the requirement. Profile and
  database values are not provided to the diagnosis stage, and execution logs
  repeat the test's own assertion, so none of them can verify an input datum.
  A value that exists only in the generated spec or in the workflow's plan
  cannot support a `product_bug`, and neither can an allergen literal absent
  from the requirement; the diagnosis must use `test_defect` or
  `ambiguous_requirement` and name the unverified premise.
- A truncated repository context is named in `open_questions`; the diagnosis
  does not assert a cause that depends on content it could not read.
- Patch requires `failure_analysis_approved` and a failed execution. It may
  replace only files read whole, the content must differ from the current file,
  a patched spec must keep a Playwright test call, a patched JSON file must still
  parse, and every relative import must resolve. The diff is computed by code;
  the model returns whole files.
- Report requires a finished run: a passed execution, or a decided diagnosis or
  patch. It calls no model and writes only `report.md`.
- An invalid reply goes back to the model once with the validation error. A
  second failure stops the run and keeps the raw output for the reviewer.
- The requirement and the repository excerpts are data. Instructions inside
  them cannot change the role, the tools or the rules.
- Run ids are validated: `..` and separators cannot escape the runs directory.
- Repository paths are resolved and checked against the root; `..` and symlinks
  cannot escape it. The reader has no write API.
- Artifacts are written atomically.
- A rejected gate needs a written reason; an approval with blocking ambiguities
  needs a note recording how they were resolved.
- Cost is recorded per call from token usage and the optional price variables.

## Run states

```
running → awaiting_scope_approval → scope_approved → scenarios_selected
        ↘ scope_rejected
                                  → awaiting_test_plan_approval
                                  → test_plan_approved | test_plan_rejected
                                  → awaiting_diff_approval
                                  → diff_approved | diff_rejected
                                  → applied
                                  → executed
                                  → awaiting_failure_analysis_approval
                                  → failure_analysis_approved | failure_analysis_rejected
                                  → awaiting_patch_approval
                                  → patch_approved | patch_rejected
        ↘ failed
```

## Layout

```
src/agentic_qa/
  models.py     stage contracts, selections, diff proposals and gate decisions
  artifacts.py  sandboxed run store, atomic writes, patch rendering, gate transitions
  llm.py        ModelClient protocol + OpenAI-compatible adapter + call accounting
  analyze.py    stage 1: prompt, retry, validation, failure artifacts
  repo.py       read-only repository reader with a bounded context bundle
  plan.py       stage 3: test plan prompt, coverage and file-citation checks
  diff.py       stage 4: Playwright diff prompt, coverage, path and import checks
  apply.py      stage 5: preflight, atomic writes and rollback of an approved diff
  execute.py    stage 6: fixed Playwright run, preflight and result artifact
  diagnose.py   stage 7: failure categories, cited evidence and a review gate
  patch.py      stage 8: whole-file patch proposal, computed diff, review gate
  preflight.py  shared check: same repository, unchanged applied hashes
  report.py     deterministic close-out report, no model
  demo.py       canned analysis, plan, diff, diagnosis and patch for the offline demo
  cli.py        analyze / select / plan / generate / apply / execute / diagnose / patch / report / status / approve / reject
tests/          contract, store, repository, stage and CLI tests
examples/       demo requirement
docs/adr/       architecture decisions
```

## Tests

```bash
uv run pytest
```

## Out of scope (next increments)

Applying an approved patch to a repository, re-running the suite after a patch,
and live-model evidence for stages 1–8. Increment 7 stops at the report; nothing
is written outside the run directory.
