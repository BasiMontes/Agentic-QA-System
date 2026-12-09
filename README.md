# Agentic QA System

Increment 1 of Project B: **requirement → traceable scenario list**, with typed
contracts, artifacts on disk and a human gate before anything else happens.

This is not a chatbot that writes tests. It is one stage of a workflow: a typed
input, a typed output, a stop condition.

## What this increment does

`qa analyze` reads a Markdown requirement with acceptance criteria and writes a
run directory:

| File | Content |
|---|---|
| `requirement.md` | immutable copy of the input |
| `analysis.json` | requirement, acceptance criteria, ranked scenarios, assumptions and ambiguities, all validated by Pydantic |
| `decisions.json` | the `scope` gate, `pending` until a human decides |
| `run.json` | status, model calls, tokens, cost and latency per call |
| `raw_model_output.txt` | only when the model reply never validated |

Every scenario references an acceptance criterion that exists in the same
artifact. The run stops at `awaiting_scope_approval`; `qa approve` or `qa
reject` records the decision. No code generation, no repository writes.

## Quickstart

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync

# Offline demo: canned analysis of examples/requirement.md, no API key needed
uv run qa analyze examples/requirement.md --fake --run-id demo-001

uv run qa status demo-001
uv run qa approve demo-001 --by your-name --note "traces included"
```

Live run against a model API:

```bash
cp .env.example .env   # set QA_MODEL_API_KEY, QA_MODEL_NAME, QA_MODEL_BASE_URL
uv run qa analyze examples/requirement.md
```

Any OpenAI-compatible endpoint works: OpenAI, DeepSeek, OpenRouter, Groq,
Ollama. Swapping providers is a base URL and a model name.

## Contract rules

- A scenario that references an unknown acceptance criterion rejects the whole reply.
- Scenario ids are unique; ranks are unique and contiguous from 1.
- Unknown fields are rejected, not ignored.
- An invalid reply goes back to the model once with the validation error. A
  second failure stops the run and keeps the raw output for the reviewer.
- The requirement document is data. The prompt says so; instructions inside it
  cannot change the role, the tools or the rules.
- Run ids are validated: `..` and separators cannot escape the runs directory.
- Artifacts are written atomically.
- A rejected gate needs a written reason; an approval with blocking ambiguities
  needs a note recording how they were resolved.
- Cost is recorded per call from token usage and the optional price variables.

## Run states

```
running → awaiting_scope_approval → scope_approved
                                 ↘ scope_rejected
        ↘ failed
```

## Layout

```
src/agentic_qa/
  models.py     stage contracts and gate decisions
  artifacts.py  sandboxed run store, atomic writes, gate transitions
  llm.py        ModelClient protocol + OpenAI-compatible adapter
  analyze.py    stage 1: prompt, retry, validation, failure artifacts
  demo.py       canned analysis for the offline demo
  cli.py        analyze / status / approve / reject
tests/          contract, store, stage and CLI tests
examples/       demo requirement
docs/adr/       architecture decisions
```

## Tests

```bash
uv run pytest
```

## Out of scope (next increments)

Scenario selection, test design, Playwright automation, code review, execution,
failure analysis and patch proposals. This increment only proves the contract,
the artifact store and the gate.
