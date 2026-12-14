import json
from pathlib import Path

import pytest

from agentic_qa.artifacts import RunStore
from agentic_qa.llm import ModelError, ModelResponse
from agentic_qa.plan import PlanError, plan_test_cases
from agentic_qa.repo import RepoReader
from tests.factories import analysis_output, model_calls, plan_payload

REQUIREMENT = "# REQ-1 Weekly menu\n\n- AC-1 the menu excludes declared allergens\n"


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "tests/components/ui").mkdir(parents=True)
    (repo / "package.json").write_text('{"name": "app"}')
    (repo / "tests/components/ui/UiBase.ts").write_text("export class UiBase {}")
    return repo


def ready_store(tmp_path: Path, selected: tuple[str, ...] = ("SC-1", "SC-2")) -> RunStore:
    store = RunStore.create(tmp_path / "runs", "r1")
    store.start(REQUIREMENT)
    store.complete_analysis(analysis_output(), model_calls())
    store.decide("scope", approved=True, decided_by="ana", note="resolved")
    store.select(list(selected), decided_by="ana")
    return store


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


def valid_plan_json(files: list[str], selected: tuple[str, ...] = ("SC-1", "SC-2")) -> str:
    return json.dumps(
        plan_payload(files=tuple(files), selected=selected), ensure_ascii=False
    )


def test_plan_is_stored_after_selection(tmp_path):
    store = ready_store(tmp_path)
    reader = RepoReader(make_repo(tmp_path))
    files = reader.framework_context().context.files
    client = FakeClient([valid_plan_json(files)])

    plan = plan_test_cases(store, reader, client)

    assert plan.cases[0].scenario_ref == "SC-1"
    record = store.record()
    assert record.status == "awaiting_test_plan_approval"
    assert record.stage == "plan"
    assert len(record.calls) == 2
    assert store.path("repo_context.json").exists()
    assert [decision.gate for decision in store.decisions()] == ["scope", "test_plan"]
    prompt = client.prompts[0]
    assert "SELECTED_SCENARIOS: SC-1, SC-2" in prompt
    assert f"FRAMEWORK_FILES: {', '.join(files)}" in prompt


def test_plan_is_retried_with_validation_feedback(tmp_path):
    store = ready_store(tmp_path)
    reader = RepoReader(make_repo(tmp_path))
    files = reader.framework_context().context.files
    client = FakeClient(["not json", valid_plan_json(files)])

    plan_test_cases(store, reader, client)

    assert len(store.record().calls) == 3
    assert "rejected by the contract validator" in client.prompts[1]
    assert store.record().status == "awaiting_test_plan_approval"


def test_every_selected_scenario_needs_a_case(tmp_path):
    store = ready_store(tmp_path)
    reader = RepoReader(make_repo(tmp_path))
    files = reader.framework_context().context.files
    incomplete = valid_plan_json(files, selected=("SC-1",))
    client = FakeClient([incomplete, incomplete])

    with pytest.raises(PlanError, match="without a case: SC-2"):
        plan_test_cases(store, reader, client)

    record = store.record()
    assert record.status == "failed"
    assert record.stage == "plan"
    assert store.path("raw_model_output_plan.txt").exists()


def test_plan_cannot_cite_files_that_were_not_read(tmp_path):
    store = ready_store(tmp_path)
    reader = RepoReader(make_repo(tmp_path))
    invented = valid_plan_json(["tests/components/ui/InventedPage.ts"])
    client = FakeClient([invented, invented])

    with pytest.raises(PlanError, match="not read"):
        plan_test_cases(store, reader, client)


def test_plan_cannot_reference_unselected_scenarios(tmp_path):
    store = ready_store(tmp_path, selected=("SC-1",))
    reader = RepoReader(make_repo(tmp_path))
    files = reader.framework_context().context.files
    extra = valid_plan_json(files, selected=("SC-1", "SC-2"))
    client = FakeClient([extra, extra])

    with pytest.raises(PlanError, match="unselected scenarios: SC-2"):
        plan_test_cases(store, reader, client)


def test_model_error_fails_the_plan_stage(tmp_path):
    store = ready_store(tmp_path)
    reader = RepoReader(make_repo(tmp_path))
    client = FakeClient([ModelError("connection refused")])

    with pytest.raises(PlanError, match="connection refused"):
        plan_test_cases(store, reader, client)

    record = store.record()
    assert record.status == "failed"
    assert record.stage == "plan"


def test_plan_cannot_invent_profile_allergens(tmp_path):
    store = ready_store(tmp_path)
    reader = RepoReader(make_repo(tmp_path))
    files = reader.framework_context().context.files
    payload = plan_payload(files=tuple(files), selected=("SC-1", "SC-2"))
    payload["cases"][0]["data"] = {"allergens": "cacahuete, gluten"}
    invented = json.dumps(payload, ensure_ascii=False)
    client = FakeClient([invented, invented])

    with pytest.raises(PlanError, match="read at runtime"):
        plan_test_cases(store, reader, client)

    assert "not invented in plan data" in client.prompts[1]
