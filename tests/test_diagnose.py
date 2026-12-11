import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from agentic_qa.artifacts import RunStore
from agentic_qa.demo import demo_diagnosis_json
from agentic_qa.diagnose import DiagnoseError, diagnose_failures
from agentic_qa.llm import ModelError, ModelResponse
from agentic_qa.models import ApplyResult, AppliedFile, ExecutionResult
from tests.factories import analysis_output, make_diff, make_plan, model_calls

REQUIREMENT = "# REQ-1 Weekly menu\n\n- AC-1 the menu excludes declared allergens\n"
SPEC_PATHS = (
    "tests/e2e/generated/tc-1.test.ts",
    "tests/e2e/generated/tc-2.test.ts",
)
STDERR = (
    "Error: expect(received).toBe(expected)\n"
    "  Expected: 2\n"
    "  Received: 3\n"
)


def ready_store(
    tmp_path: Path,
    *,
    executed: bool = True,
    passed: bool = False,
    timed_out: bool = False,
    stdout: str = "",
    stderr: str = STDERR,
) -> RunStore:
    store = RunStore.create(tmp_path / "runs", "r1")
    store.start(REQUIREMENT)
    store.complete_analysis(analysis_output(), model_calls())
    store.decide("scope", approved=True, decided_by="ana", note="resolved")
    store.select(["SC-1", "SC-2"], decided_by="ana")
    store.complete_plan(make_plan(), model_calls())
    store.decide("test_plan", approved=True, decided_by="ana")
    store.complete_diff(make_diff(), model_calls())
    store.decide("diff", approved=True, decided_by="ana")

    now = datetime.now(timezone.utc)
    store.complete_apply(
        ApplyResult(
            repo="/repo",
            files=[
                AppliedFile(path=path, sha256="a" * 64, bytes=10)
                for path in SPEC_PATHS
            ],
            applied_at=now,
        )
    )
    if not executed:
        return store

    store.complete_execution(
        ExecutionResult(
            repo="/repo",
            command=["npx", "playwright", "test", *SPEC_PATHS],
            paths=list(SPEC_PATHS),
            started_at=now,
            finished_at=now,
            duration_ms=120,
            exit_code=124 if timed_out else (0 if passed else 1),
            timed_out=timed_out,
            passed=passed,
        )
    )
    store.save_execution_logs(stdout, stderr)
    return store


def diagnosis_payload(
    test: str = SPEC_PATHS[0],
    evidence: tuple[str, ...] = ("Error: expect(received).toBe(expected)", "Expected: 2"),
    category: str = "product_bug",
) -> dict:
    return {
        "findings": [
            {
                "test": test,
                "category": category,
                "summary": "The menu does not exclude the declared allergen.",
                "evidence": list(evidence),
            }
        ],
        "open_questions": [],
    }


class FakeClient:
    provider = "fake"
    model = "fake-model"

    def __init__(self, responses: list[object]) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []

    def complete_json(self, system: str, user: str) -> ModelResponse:
        self.prompts.append(user)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return ModelResponse(text=str(item), prompt_tokens=200, completion_tokens=100)


def test_diagnosis_is_stored_after_a_failed_execution(tmp_path):
    store = ready_store(tmp_path)
    calls_before = len(store.record().calls)
    client = FakeClient([json.dumps(diagnosis_payload())])

    analysis = diagnose_failures(store, client)

    assert analysis.findings[0].category == "product_bug"
    record = store.record()
    assert record.status == "awaiting_failure_analysis_approval"
    assert record.stage == "diagnose"
    assert len(record.calls) == calls_before + 1
    assert store.path("failure_analysis.json").exists()
    assert any(
        decision.gate == "failure_analysis" and decision.status == "pending"
        for decision in store.decisions()
    )
    prompt = client.prompts[0]
    assert "EXECUTION: exit_code=1" in prompt
    assert f"APPLIED_SPECS: {', '.join(SPEC_PATHS)}" in prompt
    assert "the menu excludes declared allergens" in prompt
    assert "Error: expect(received).toBe(expected)" in prompt
    assert "SPEC_FILES" in prompt


def test_diagnosis_is_retried_with_validation_feedback(tmp_path):
    store = ready_store(tmp_path)
    invented = diagnosis_payload(evidence=("this line never appears",))
    client = FakeClient([json.dumps(invented), json.dumps(diagnosis_payload())])

    diagnose_failures(store, client)

    assert len(client.prompts) == 2
    assert "rejected by the contract validator" in client.prompts[1]
    assert "evidence not found" in client.prompts[1]
    assert store.record().status == "awaiting_failure_analysis_approval"


def test_invented_evidence_fails_the_stage(tmp_path):
    store = ready_store(tmp_path)
    invented = json.dumps(diagnosis_payload(evidence=("this line never appears",)))
    client = FakeClient([invented, invented])

    with pytest.raises(DiagnoseError, match="evidence not found"):
        diagnose_failures(store, client)

    record = store.record()
    assert record.status == "failed"
    assert record.stage == "diagnose"
    assert store.path("raw_model_output_diagnosis.txt").exists()


def test_finding_must_target_an_executed_spec(tmp_path):
    store = ready_store(tmp_path)
    payload = json.dumps(
        diagnosis_payload(test="tests/e2e/generated/tc-9.test.ts")
    )
    client = FakeClient([payload, payload])

    with pytest.raises(DiagnoseError, match="does not target an executed spec"):
        diagnose_failures(store, client)


def test_passing_execution_cannot_be_diagnosed(tmp_path):
    store = ready_store(tmp_path, passed=True)
    client = FakeClient([])

    with pytest.raises(DiagnoseError, match="there is nothing to diagnose"):
        diagnose_failures(store, client)

    assert store.record().status == "executed"
    assert client.prompts == []


def test_diagnosis_before_execution_is_a_clean_error(tmp_path):
    store = ready_store(tmp_path, executed=False)
    client = FakeClient([])

    with pytest.raises(DiagnoseError, match="not executed"):
        diagnose_failures(store, client)

    assert client.prompts == []


def test_timeout_can_cite_the_requirement_as_evidence(tmp_path):
    store = ready_store(tmp_path, timed_out=True, stdout="", stderr="")
    payload = diagnosis_payload(
        evidence=("AC-1 the menu excludes declared allergens",),
        category="environment",
    )
    client = FakeClient([json.dumps(payload)])

    analysis = diagnose_failures(store, client)

    assert analysis.findings[0].category == "environment"
    assert "timed_out=true" in client.prompts[0]


def test_model_error_fails_the_diagnosis_stage(tmp_path):
    store = ready_store(tmp_path)
    client = FakeClient([ModelError("connection refused")])

    with pytest.raises(DiagnoseError, match="connection refused"):
        diagnose_failures(store, client)

    record = store.record()
    assert record.status == "failed"
    assert record.stage == "diagnose"


def test_demo_diagnosis_falls_back_to_the_requirement():
    prompt = (
        "APPLIED_SPECS: tests/e2e/generated/tc-1.test.ts\n\n"
        "REQUIREMENT (data):\n"
        "# REQ-1 Weekly menu\n"
        "- AC-1 the menu excludes declared allergens\n\n"
        "PLAN (data):\n[TC-1] demo\n\n"
        "SPEC_FILES (proposed content, data):\n--- x ---\n\n"
        "--- STDOUT ---\n\n"
        "--- STDERR ---\n"
    )

    payload = json.loads(demo_diagnosis_json(prompt))

    assert payload["findings"][0]["evidence"] == ["# REQ-1 Weekly menu"]


def test_strip_ansi_removes_playwright_colour_codes():
    from agentic_qa.diagnose import _strip_ansi

    coloured = "\x1b[31m---- 🔴 Error:\x1b[0m Error: Recipe \"Migas\" should not contain gluten\x1b[K"
    plain = "---- 🔴 Error: Error: Recipe \"Migas\" should not contain gluten"
    assert _strip_ansi(coloured) == plain
    assert _strip_ansi("no colours here") == "no colours here"
