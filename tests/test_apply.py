from pathlib import Path

import pytest

from agentic_qa.apply import ApplyError, apply_diff
from agentic_qa.artifacts import REPO_CONTEXT_DIFF_FILE, RunStore
from agentic_qa.models import RepoContext
from agentic_qa.repo import RepoReader
from tests.factories import analysis_output, make_diff, make_plan, model_calls

REQUIREMENT = "# REQ-1 Weekly menu\n\n- AC-1 the menu excludes declared allergens\n"


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "tests/components/ui").mkdir(parents=True, exist_ok=True)
    (repo / "package.json").write_text('{"name": "app"}\n')
    (repo / "tests/components/ui/UiBase.ts").write_text("export class UiBase {}\n")
    return repo


def diff_ready_store(tmp_path: Path, repo: Path) -> RunStore:
    store = RunStore.create(tmp_path / "runs", "r1")
    store.start(REQUIREMENT)
    store.complete_analysis(analysis_output(), model_calls())
    store.decide("scope", approved=True, decided_by="ana", note="resolved")
    store.select(["SC-1", "SC-2"], decided_by="ana")
    store.complete_plan(make_plan(selected=("SC-1", "SC-2")), model_calls())
    store.decide("test_plan", approved=True, decided_by="ana")
    store.complete_diff(make_diff(("TC-1", "TC-2")), model_calls())
    bundle = RepoReader(repo).framework_context()
    store.save_repo_context(bundle.context, REPO_CONTEXT_DIFF_FILE)
    return store


def approved_store(tmp_path: Path, repo: Path) -> RunStore:
    store = diff_ready_store(tmp_path, repo)
    store.decide("diff", approved=True, decided_by="ana")
    return store


def test_apply_writes_the_approved_files_and_records_proof(tmp_path):
    repo = make_repo(tmp_path)
    store = approved_store(tmp_path, repo)
    expected = make_diff(("TC-1",)).files[0]

    result = apply_diff(store, RepoReader(repo))

    target = repo / "tests/e2e/generated/tc-1.test.ts"
    assert target.read_text() == expected.content
    assert result.files[0].path == "tests/e2e/generated/tc-1.test.ts"
    assert result.files[0].bytes == len(expected.content.encode("utf-8"))
    assert len(result.files[0].sha256) == 64
    record = store.record()
    assert record.status == "applied"
    assert record.stage == "apply"
    assert store.apply_result().repo == str(repo.resolve())


def test_apply_needs_an_approved_diff(tmp_path):
    repo = make_repo(tmp_path)
    store = diff_ready_store(tmp_path, repo)

    with pytest.raises(ApplyError, match="not diff_approved"):
        apply_diff(store, RepoReader(repo))

    assert not (repo / "tests/e2e/generated/tc-1.test.ts").exists()


def test_apply_refuses_a_conflict_before_writing_anything(tmp_path):
    repo = make_repo(tmp_path)
    store = approved_store(tmp_path, repo)
    existing = repo / "tests/e2e/generated/tc-1.test.ts"
    existing.parent.mkdir(parents=True)
    existing.write_text("do not overwrite\n")

    with pytest.raises(ApplyError, match="already exists"):
        apply_diff(store, RepoReader(repo))

    assert existing.read_text() == "do not overwrite\n"
    assert not (repo / "tests/e2e/generated/tc-2.test.ts").exists()
    assert store.record().status == "diff_approved"


def test_apply_refuses_a_repository_that_does_not_match_the_diff(tmp_path):
    repo = make_repo(tmp_path)
    store = approved_store(tmp_path, repo)
    store.save_repo_context(
        RepoContext(files=["package.json", "gone.ts"], total_chars=10),
        REPO_CONTEXT_DIFF_FILE,
    )

    with pytest.raises(ApplyError, match="does not match"):
        apply_diff(store, RepoReader(repo))


def test_apply_rolls_back_when_a_write_fails(tmp_path, monkeypatch):
    from agentic_qa import apply as apply_module

    repo = make_repo(tmp_path)
    store = approved_store(tmp_path, repo)
    original = apply_module._write_new_file
    calls = {"count": 0}

    def failing_write(root, relative, content):
        calls["count"] += 1
        if calls["count"] == 2:
            raise OSError("disk full")
        original(root, relative, content)

    monkeypatch.setattr(apply_module, "_write_new_file", failing_write)

    with pytest.raises(ApplyError, match="rolled back"):
        apply_diff(store, RepoReader(repo))

    assert not (repo / "tests/e2e/generated/tc-1.test.ts").exists()
    assert not (repo / "tests/e2e/generated/tc-2.test.ts").exists()
    assert store.record().status == "diff_approved"
