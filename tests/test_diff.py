import json
from pathlib import Path

import pytest

from agentic_qa.artifacts import RunStore
from agentic_qa.diff import DiffError, generate_diff
from agentic_qa.llm import ModelError, ModelResponse
from agentic_qa.repo import RepoReader
from tests.factories import (
    analysis_output,
    diff_payload,
    make_plan,
    model_calls,
)

REQUIREMENT = "# REQ-1 Weekly menu\n\n- AC-1 the menu excludes declared allergens\n"


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "tests/components/ui").mkdir(parents=True)
    (repo / "tests/e2e").mkdir()
    (repo / "package.json").write_text('{"name": "app"}')
    (repo / "tests/components/ui/UiBase.ts").write_text("export class UiBase {}\n")
    (repo / "tests/e2e/menu.test.ts").write_text("test('menu', () => {})\n")
    return repo


def ready_store(
    tmp_path: Path, selected: tuple[str, ...] = ("SC-1", "SC-2")
) -> RunStore:
    store = RunStore.create(tmp_path / "runs", "r1")
    store.start(REQUIREMENT)
    store.complete_analysis(analysis_output(), model_calls())
    store.decide("scope", approved=True, decided_by="ana", note="resolved")
    store.select(list(selected), decided_by="ana")
    store.complete_plan(make_plan(selected=selected), model_calls())
    store.decide("test_plan", approved=True, decided_by="ana")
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


def valid_diff_json(case_ids: tuple[str, ...] = ("TC-1", "TC-2")) -> str:
    return json.dumps(diff_payload(case_ids), ensure_ascii=False)


def test_diff_is_stored_after_an_approved_plan(tmp_path):
    store = ready_store(tmp_path)
    reader = RepoReader(make_repo(tmp_path))
    client = FakeClient([valid_diff_json()])

    diff = generate_diff(store, reader, client)

    assert [file.case_ids for file in diff.files] == [["TC-1"], ["TC-2"]]
    record = store.record()
    assert record.status == "awaiting_diff_approval"
    assert record.stage == "diff"
    assert len(record.calls) == 3
    assert store.path("diff.json").exists()
    assert store.path("diff.patch").exists()
    assert store.path("repo_context_diff.json").exists()
    prompt = client.prompts[0]
    assert "TEST_CASES: TC-1, TC-2" in prompt
    assert "FRAMEWORK_FILES:" in prompt


def test_diff_is_retried_with_validation_feedback(tmp_path):
    store = ready_store(tmp_path)
    reader = RepoReader(make_repo(tmp_path))
    client = FakeClient(["not json", valid_diff_json()])

    generate_diff(store, reader, client)

    assert len(store.record().calls) == 4
    assert "rejected by the contract validator" in client.prompts[1]
    assert store.record().status == "awaiting_diff_approval"


def test_every_plan_case_needs_a_generated_file(tmp_path):
    store = ready_store(tmp_path)
    reader = RepoReader(make_repo(tmp_path))
    incomplete = valid_diff_json(("TC-1",))
    client = FakeClient([incomplete, incomplete])

    with pytest.raises(DiffError, match="without a generated file: TC-2"):
        generate_diff(store, reader, client)

    record = store.record()
    assert record.status == "failed"
    assert record.stage == "diff"
    assert store.path("raw_model_output_diff.txt").exists()


def test_diff_cannot_reference_unknown_cases(tmp_path):
    store = ready_store(tmp_path, selected=("SC-1",))
    reader = RepoReader(make_repo(tmp_path))
    extra = valid_diff_json(("TC-1", "TC-9"))
    client = FakeClient([extra, extra])

    with pytest.raises(DiffError, match="unknown cases: TC-9"):
        generate_diff(store, reader, client)


def test_diff_cannot_overwrite_an_existing_file(tmp_path):
    store = ready_store(tmp_path, selected=("SC-1",))
    reader = RepoReader(make_repo(tmp_path))
    payload = diff_payload(("TC-1",))
    payload["files"][0]["path"] = "tests/e2e/menu.test.ts"
    client = FakeClient([json.dumps(payload)] * 2)

    with pytest.raises(DiffError, match="already exists"):
        generate_diff(store, reader, client)


def test_relative_imports_must_resolve_to_a_known_file(tmp_path):
    store = ready_store(tmp_path, selected=("SC-1",))
    reader = RepoReader(make_repo(tmp_path))
    payload = diff_payload(("TC-1",))
    payload["files"][0]["content"] = (
        "import { helper } from './helpers';\n\ntest('x', async () => {});\n"
    )
    client = FakeClient([json.dumps(payload)] * 2)

    with pytest.raises(DiffError, match="relative import does not resolve"):
        generate_diff(store, reader, client)


def test_generated_file_needs_a_test_call(tmp_path):
    store = ready_store(tmp_path, selected=("SC-1",))
    reader = RepoReader(make_repo(tmp_path))
    payload = diff_payload(("TC-1",))
    payload["files"][0]["content"] = "const unused = 1;\n"
    client = FakeClient([json.dumps(payload)] * 2)

    with pytest.raises(DiffError, match="no Playwright test call"):
        generate_diff(store, reader, client)


def test_model_error_fails_the_diff_stage(tmp_path):
    store = ready_store(tmp_path)
    reader = RepoReader(make_repo(tmp_path))
    client = FakeClient([ModelError("connection refused")])

    with pytest.raises(DiffError, match="connection refused"):
        generate_diff(store, reader, client)

    record = store.record()
    assert record.status == "failed"
    assert record.stage == "diff"


def test_diff_rejects_hardcoded_profile_allergens(tmp_path):
    store = ready_store(tmp_path, selected=("SC-1",))
    reader = RepoReader(make_repo(tmp_path))
    payload = diff_payload(("TC-1",))
    payload["files"][0]["content"] = (
        "const declaredAllergens = ['cacahuete', 'gluten'];\n"
        "test('x', async () => {});\n"
    )
    client = FakeClient([json.dumps(payload)] * 2)

    with pytest.raises(DiffError, match="profile allergens are hardcoded"):
        generate_diff(store, reader, client)

    assert "read them from the profile at runtime" in client.prompts[1]


def test_diff_accepts_allergens_read_from_the_profile(tmp_path):
    store = ready_store(tmp_path, selected=("SC-1",))
    reader = RepoReader(make_repo(tmp_path))
    payload = diff_payload(("TC-1",))
    payload["files"][0]["content"] = (
        "test.use({ role: 'alergia' });\n"
        "test('x', async ({ api }) => {\n"
        "  const [, profile] = await api.profiles.getOwnProfile();\n"
        "  const declaredAllergens = profile.alergenos;\n"
        "  expect(declaredAllergens).toBeDefined();\n"
        "});\n"
    )
    client = FakeClient([json.dumps(payload)])

    generate_diff(store, reader, client)

    assert store.record().status == "awaiting_diff_approval"


def test_diff_requires_a_persona_when_it_reads_a_profile(tmp_path):
    store = ready_store(tmp_path, selected=("SC-1",))
    reader = RepoReader(make_repo(tmp_path))
    payload = diff_payload(("TC-1",))
    payload["files"][0]["content"] = (
        "test('x', async ({ api }) => {\n"
        "  const [, profile] = await api.profiles.getOwnProfile();\n"
        "  expect(profile.alergenos).toBeDefined();\n"
        "});\n"
    )
    client = FakeClient([json.dumps(payload)] * 2)

    with pytest.raises(DiffError, match="without selecting a persona"):
        generate_diff(store, reader, client)

    assert "test.use({ role: ... })" in client.prompts[1]
