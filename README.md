# Agentic QA System

Increments 1–4 of Project B: a gated workflow from a requirement to an applied,
reviewed Playwright diff. Typed contracts, artifacts on disk, a human gate at
every stop, and read-only access to the repository until the apply step.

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

The run ends at `applied`. Executing the new specs is a later increment.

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
```

Live run against a model API:

```bash
cp .env.example .env   # set QA_MODEL_API_KEY, QA_MODEL_NAME, QA_MODEL_BASE_URL
uv run qa analyze examples/requirement.md
```

Any OpenAI-compatible endpoint works: OpenAI, Gemini, DeepSeek, OpenRouter,
Groq, Ollama. Swapping providers is a base URL and a model name. `QA_REPO_PATH`
can replace `--repo` for the plan and generate stages.

## Contract rules

- Unknown fields are rejected, not ignored.
- A scenario that references an unknown acceptance criterion rejects the whole reply.
- Scenario ids are unique; ranks are unique and contiguous from 1.
- The test plan must cover every selected scenario and cite only files that were read.
- The diff must cover every plan case exactly once, create only new specs under
  `tests/e2e`, resolve every relative import and contain a Playwright test call.
- Apply requires `diff_approved`, a repository that still matches the diff
  stage's context, and new target paths only; a failed write is rolled back.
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
  demo.py       canned analysis, plan and diff for the offline demo
  cli.py        analyze / select / plan / generate / apply / status / approve / reject
tests/          contract, store, repository, stage and CLI tests
examples/       demo requirement
docs/adr/       architecture decisions
```

## Tests

```bash
uv run pytest
```

## Out of scope (next increments)

Executing the applied specs, test review, failure analysis and patch proposals.
Increment 4 stops after the approved diff is written.
