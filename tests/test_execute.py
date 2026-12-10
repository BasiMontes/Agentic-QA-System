from pathlib import Path

import pytest

from agentic_qa.apply import apply_diff
from agentic_qa.artifacts import REPO_CONTEXT_DIFF_FILE, RunStore
from agentic_qa.execute import CommandOutput, ExecuteError, execute_applied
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


def applied_store(tmp_path: Path, repo: Path) -> RunStore:
    store = diff_ready_store(tmp_path, repo)
    store.decide("diff", approved=True, decided_by="ana")
    apply_diff(store, RepoReader(repo))
    return store


class FakeRunner:
    def __init__(self, output: CommandOutput) -> None:
        self.output = output
        self.calls: list[tuple[list[str], Path, float]] = []

    def run(self, argv: list[str], cwd: Path, timeout: float) -> CommandOutput:
        self.calls.append((argv, cwd, timeout))
        return self.output


class FailingRunner:
    def run(self, argv: list[str], cwd: Path, timeout: float) -> CommandOutput:
        raise OSError("npx not found")


def test_execution_records_command_logs_and_result(tmp_path):
    repo = make_repo(tmp_path)
    store = applied_store(tmp_path, repo)
    runner = FakeRunner(CommandOutput(0, "2 passed (1.2s)\n", ""))

    result = execute_applied(store, RepoReader(repo), runner)

    argv, cwd, timeout = runner.calls[0]
    assert argv == [
        "npx",
        "playwright",
        "test",
        "tests/e2e/generated/tc-1.test.ts",
        "tests/e2e/generated/tc-2.test.ts",
    ]
    assert cwd == repo.resolve()
    assert timeout == 900.0
    assert result.passed is True
    assert result.exit_code == 0
    record = store.record()
    assert record.status == "executed"
    assert record.stage == "execute"
    assert store.path("execution.json").exists()
    assert store.path("execution_stdout.txt").read_text() == "2 passed (1.2s)\n"
    assert store.path("execution_stderr.txt").read_text() == ""


def test_failing_tests_are_recorded_not_treated_as_a_pipeline_error(tmp_path):
    repo = make_repo(tmp_path)
    store = applied_store(tmp_path, repo)
    runner = FakeRunner(CommandOutput(1, "1 failed\n", "boom\n"))

    result = execute_applied(store, RepoReader(repo), runner)

    assert result.passed is False
    assert store.record().status == "executed"
    assert store.path("execution_stderr.txt").read_text() == "boom\n"


def test_a_timeout_is_recorded_with_its_own_exit_code(tmp_path):
    repo = make_repo(tmp_path)
    store = applied_store(tmp_path, repo)
    runner = FakeRunner(CommandOutput(124, "", "timed out\n", timed_out=True))

    result = execute_applied(store, RepoReader(repo), runner)

    assert result.timed_out is True
    assert result.exit_code == 124
    assert result.passed is False
    assert store.record().status == "executed"


def test_execution_needs_an_applied_run(tmp_path):
    repo = make_repo(tmp_path)
    store = diff_ready_store(tmp_path, repo)

    with pytest.raises(ExecuteError, match="not applied"):
        execute_applied(store, RepoReader(repo), FakeRunner(CommandOutput(0, "", "")))


def test_execution_refuses_a_file_that_changed_since_apply(tmp_path):
    repo = make_repo(tmp_path)
    store = applied_store(tmp_path, repo)
    (repo / "tests/e2e/generated/tc-1.test.ts").write_text("changed\n")

    with pytest.raises(ExecuteError, match="changed since apply"):
        execute_applied(store, RepoReader(repo), FakeRunner(CommandOutput(0, "", "")))

    assert store.record().status == "applied"


def test_execution_refuses_a_different_repository(tmp_path):
    repo = make_repo(tmp_path)
    store = applied_store(tmp_path, repo)
    other = tmp_path / "other"
    (other / "tests/e2e/generated").mkdir(parents=True)

    with pytest.raises(ExecuteError, match="was applied to"):
        execute_applied(store, RepoReader(other), FakeRunner(CommandOutput(0, "", "")))


def test_runner_failure_fails_the_stage_and_keeps_the_error(tmp_path):
    repo = make_repo(tmp_path)
    store = applied_store(tmp_path, repo)

    with pytest.raises(ExecuteError, match="could not run Playwright"):
        execute_applied(store, RepoReader(repo), FailingRunner())

    record = store.record()
    assert record.status == "failed"
    assert record.stage == "execute"
    assert store.path("execution_stderr.txt").read_text() == "npx not found"
