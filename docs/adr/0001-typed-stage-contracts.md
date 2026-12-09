# ADR-0001: Typed stage contracts, artifacts on disk, provider-agnostic model access

- Status: Accepted
- Date: 2026-12-09

## Context

Increment 1 turns a requirement into a scenario list. The system will grow into
eight gated stages, so the first increment must establish the rules every later
stage inherits: what an artifact is, where it lives and how a human stops the
workflow without losing state. A free-text model reply would make traceability
unverifiable and later stages unbuildable.

## Decision

1. **Contracts are Pydantic models.** `AnalysisOutput` is the only accepted
   shape of the stage output. It rejects unknown fields and enforces that every
   scenario references an existing acceptance criterion. A reply that does not
   validate is not an artifact.
2. **The model proposes, code decides.** Validation happens in Python, not in
   the prompt. An invalid reply is retried once with the validator error
   attached; then the run fails and the raw reply is kept for the reviewer.
3. **Artifacts on disk are the memory.** Each run owns `runs/<run-id>/` with
   the input snapshot, the validated output, the gate decisions and the run
   record. Nothing downstream depends on chat history. Run ids are validated
   and writes are atomic.
4. **Gates are data, not prompts.** A gate decision is a typed record with
   author, timestamp and note. Rejections require a reason. An approval cannot
   silently ignore a blocking ambiguity.
5. **One model protocol, one adapter.** `ModelClient.complete_json` is the
   only way a stage talks to a model. The OpenAI-compatible adapter covers
   OpenAI, DeepSeek, OpenRouter, Groq and Ollama; provider choice is
   configuration, not code.

## Consequences

- Later stages can read a run directory and trust its contracts.
- A provider swap does not touch stage logic; tests use the protocol with a
  fake client.
- Cost and latency are recorded per call from day one.
- Adding a stage means adding a contract, a store transition and a gate; the
  store may need to generalize its single-gate decision logic when stage 3
  arrives.
- The strict schema may reject replies a lenient parser would accept. That is
  intentional: a rejected reply is visible and retried, not silently repaired.
