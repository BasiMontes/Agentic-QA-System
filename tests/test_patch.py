import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from agentic_qa.artifacts import RunStore
from agentic_qa.llm import ModelError, ModelResponse
from agentic_qa.models import (
    ApplyResult,
    AppliedFile,
    ExecutionResult,
    FailureAnalysis,
)
from agentic_qa.patch import PatchError, propose_patch
from agentic_qa.repo import RepoReader
from tests.factories import analysis_output, make_diff, make_plan, model_calls

REQUIREMENT = "# REQ-1 Weekly menu\n\n- AC-1 the menu excludes declared allergens\n"
SPEC_1 = "tests/e2e/generated/tc-1.test.ts"
SPEC_2 = "tests/e2e/generated/tc-2.test.ts"
STDERR = (
    "Error: expect(received).toBe(expected)\n"
    "  Expected: 2\n"
    "  Received: 3\n"
)


def spec_content(case_id: str) -> str:
    return (
        "import { test, expect } from '@playwright/test';\n\n"
        f"test('{case_id}', async ({{ page }}) => {{\n"
        "  await page.goto('/');\n"
        "  await expect(page).toHaveTitle(/.+/);\n"
        "});\n"
    )


def patched_spec() -> str:
    return spec_content("TC-1").replace(
        "toHaveTitle(/.+/)", "toHaveTitle(/menu/)"
    )


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "tests/components/ui").mkdir(parents=True)
    (repo / "tests/e2e/generated").mkdir(parents=True)
    (repo / "package.json").write_text('{"name": "app"}')
    (repo / "tests/components/ui/UiBase.ts").write_text("export class UiBase {}\n")
    for path, case_id in ((SPEC_1, "TC-1"), (SPEC_2, "TC-2")):
        (repo / path).write_text(spec_content(case_id))
    return repo


def applied_file(repo: Path, path: str) -> AppliedFile:
    raw = (repo / path).read_bytes()
    return AppliedFile(
        path=path,
        sha256=hashlib.sha256(raw).hexdigest(),
        bytes=len(raw),
    )


def ready_store(
    tmp_path: Path,
    *,
    diagnosis_approved: bool = True,
    execution_passed: bool = False,
) -> tuple[RunStore, Path]:
    repo = make_repo(tmp_path)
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
            repo=str(repo),
            files=[applied_file(repo, SPEC_1), applied_file(repo, SPEC_2)],
            applied_at=now,
        )
    )
    store.complete_execution(
        ExecutionResult(
            repo=str(repo),
            command=["npx", "playwright", "test", SPEC_1, SPEC_2],
            paths=[SPEC_1, SPEC_2],
            started_at=now,
            finished_at=now,
            duration_ms=120,
            exit_code=0 if execution_passed else 1,
            passed=execution_passed,
        )
    )
    store.save_execution_logs("", "" if execution_passed else STDERR)
    if not diagnosis_approved:
        return store, repo

    store.complete_failure_analysis(
        FailureAnalysis.model_validate(
            {
                "findings": [
                    {
                        "test": SPEC_1,
                        "category": "product_bug",
                        "summary": "The menu keeps the declared allergen.",
                        "evidence": ["Error: expect(received).toBe(expected)"],
                    }
                ],
                "open_questions": [],
            }
        ),
        model_calls(),
    )
    store.decide("failure_analysis", approved=True, decided_by="ana")
    return store, repo


def patch_payload(
    path: str = SPEC_1,
    content: str | None = None,
    recommendation: str | None = None,
) -> dict:
    if recommendation is not None:
        return {
            "summary": "No patch belongs in this repository.",
            "files": [],
            "recommendation": recommendation,
            "open_questions": [],
        }
    return {
        "summary": "Fix the assertion in the generated spec.",
        "files": [
            {
                "path": path,
                "rationale": "The assertion checks the wrong title.",
                "content": patched_spec() if content is None else content,
            }
        ],
        "recommendation": None,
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


def test_patch_is_proposed_after_an_approved_diagnosis(tmp_path):
    store, repo = ready_store(tmp_path)
    reader = RepoReader(repo)
    calls_before = len(store.record().calls)
    client = FakeClient([json.dumps(patch_payload())])

    result = propose_patch(store, reader, client)

    assert result.repo == str(repo)
    assert result.files[0].path == SPEC_1
    assert result.files[0].content == patched_spec()
    expected_hash = hashlib.sha256((repo / SPEC_1).read_bytes()).hexdigest()
    assert result.files[0].base_sha256 == expected_hash

    record = store.record()
    assert record.status == "awaiting_patch_approval"
    assert record.stage == "patch"
    assert len(record.calls) == calls_before + 1
    assert store.path("patch.json").exists()
    assert store.path("repo_context_patch.json").exists()
    diff = store.path("patch.diff").read_text()
    assert f"diff --git a/{SPEC_1} b/{SPEC_1}" in diff
    assert f"--- a/{SPEC_1}" in diff
    assert "+  await expect(page).toHaveTitle(/menu/);" in diff
    assert (repo / SPEC_1).read_text() == spec_content("TC-1")

    prompt = client.prompts[0]
    assert "DIAGNOSIS (approved):" in prompt
    assert "PATCHABLE_FILES:" in prompt
    assert "product_bug" in prompt


def test_recommendation_writes_no_patch_diff(tmp_path):
    store, repo = ready_store(tmp_path)
    client = FakeClient(
        [json.dumps(patch_payload(recommendation="Fix the application."))]
    )

    result = propose_patch(store, RepoReader(repo), client)

    assert result.files == []
    assert result.recommendation == "Fix the application."
    assert not store.path("patch.diff").exists()
    assert store.record().status == "awaiting_patch_approval"


def test_patch_must_target_a_read_file(tmp_path):
    store, repo = ready_store(tmp_path)
    payload = json.dumps(
        patch_payload(path="tests/e2e/generated/tc-9.test.ts")
    )
    client = FakeClient([payload, payload])

    with pytest.raises(PatchError, match="not a patchable file"):
        propose_patch(store, RepoReader(repo), client)

    record = store.record()
    assert record.status == "failed"
    assert record.stage == "patch"
    assert store.path("raw_model_output_patch.txt").exists()


def test_patch_must_change_the_file(tmp_path):
    store, repo = ready_store(tmp_path)
    unchanged = json.dumps(patch_payload(content=spec_content("TC-1")))
    client = FakeClient([unchanged, unchanged])

    with pytest.raises(PatchError, match="does not change the file"):
        propose_patch(store, RepoReader(repo), client)


def test_patched_spec_keeps_a_playwright_test_call(tmp_path):
    store, repo = ready_store(tmp_path)
    payload = json.dumps(patch_payload(content="const unused = 1;\n"))
    client = FakeClient([payload, payload])

    with pytest.raises(PatchError, match="no Playwright test call"):
        propose_patch(store, RepoReader(repo), client)


def test_patched_spec_imports_must_resolve(tmp_path):
    store, repo = ready_store(tmp_path)
    content = (
        "import { helper } from './helpers';\n\n"
        "test('x', async () => {});\n"
    )
    payload = json.dumps(patch_payload(content=content))
    client = FakeClient([payload, payload])

    with pytest.raises(PatchError, match="relative import does not resolve"):
        propose_patch(store, RepoReader(repo), client)


def test_patch_is_retried_with_validation_feedback(tmp_path):
    store, repo = ready_store(tmp_path)
    client = FakeClient(
        ["not json", json.dumps(patch_payload())]
    )

    propose_patch(store, RepoReader(repo), client)

    assert len(client.prompts) == 2
    assert "rejected by the contract validator" in client.prompts[1]
    assert store.record().status == "awaiting_patch_approval"


def test_patch_before_diagnosis_approval_is_a_clean_error(tmp_path):
    store, repo = ready_store(tmp_path, diagnosis_approved=False)
    client = FakeClient([])

    with pytest.raises(PatchError, match="not failure_analysis_approved"):
        propose_patch(store, RepoReader(repo), client)

    assert client.prompts == []


def test_patch_refuses_a_changed_repository(tmp_path):
    store, repo = ready_store(tmp_path)
    (repo / SPEC_1).write_text("// changed after apply\n")
    client = FakeClient([])

    with pytest.raises(PatchError, match="changed since apply"):
        propose_patch(store, RepoReader(repo), client)

    assert client.prompts == []


def test_model_error_fails_the_patch_stage(tmp_path):
    store, repo = ready_store(tmp_path)
    client = FakeClient([ModelError("connection refused")])

    with pytest.raises(PatchError, match="connection refused"):
        propose_patch(store, RepoReader(repo), client)

    record = store.record()
    assert record.status == "failed"
    assert record.stage == "patch"


def test_applied_specs_get_the_context_budget_first(tmp_path):
    store, repo = ready_store(tmp_path)
    reader = RepoReader(repo, budget_chars=300)
    client = FakeClient([json.dumps(patch_payload())])

    result = propose_patch(store, reader, client)

    assert result.files[0].path == SPEC_1
    assert f"### FILE: {SPEC_1}" in client.prompts[0]
    patchable = client.prompts[0].split("PATCHABLE_FILES: ", 1)[1].splitlines()[0]
    assert patchable.startswith(SPEC_1)


def test_patched_json_must_still_parse(tmp_path):
    store, repo = ready_store(tmp_path)
    payload = json.dumps(
        patch_payload(path="package.json", content="{ not json")
    )
    client = FakeClient([payload, payload])

    with pytest.raises(PatchError, match="patched JSON does not parse"):
        propose_patch(store, RepoReader(repo), client)
