from pathlib import Path

from agentic_qa.cli import main
from agentic_qa.models import AnalysisOutput

REQUIREMENT = "# REQ-1 Weekly menu\n\n- AC-1 the menu excludes declared allergens\n"


def run_demo(tmp_path: Path) -> Path:
    requirement = tmp_path / "requirement.md"
    requirement.write_text(REQUIREMENT)
    runs = tmp_path / "runs"
    assert main(
        ["analyze", str(requirement), "--fake", "--run-id", "r1", "--runs-dir", str(runs)]
    ) == 0
    return runs


def test_analyze_writes_artifacts_and_stops_at_scope(tmp_path, capsys):
    runs = run_demo(tmp_path)
    output = capsys.readouterr().out

    analysis = AnalysisOutput.model_validate_json(
        (runs / "r1" / "analysis.json").read_text()
    )
    assert len(analysis.scenarios.scenarios) == 5
    assert "scope gate" not in output
    assert "qa approve r1" in output
    assert "BLOCKING" in output
    assert (runs / "r1" / "decisions.json").exists()


def test_approve_unlocks_the_scope_gate(tmp_path, capsys):
    runs = run_demo(tmp_path)
    capsys.readouterr()

    assert main(
        ["approve", "r1", "--gate", "scope", "--by", "ana", "--note", "traces included", "--runs-dir", str(runs)]
    ) == 0

    assert "scope gate approved by ana" in capsys.readouterr().out
    assert main(["status", "r1", "--runs-dir", str(runs)]) == 0
    out = capsys.readouterr().out
    assert "status:  scope_approved" in out
    assert "gate:    scope = approved by ana" in out


def test_approval_without_a_note_is_refused_when_ambiguities_block(tmp_path, capsys):
    runs = run_demo(tmp_path)
    capsys.readouterr()

    assert main(["approve", "r1", "--gate", "scope", "--by", "ana", "--runs-dir", str(runs)]) == 1

    assert "blocking ambiguities" in capsys.readouterr().err


def test_rejection_needs_a_note(tmp_path, capsys):
    runs = run_demo(tmp_path)
    capsys.readouterr()

    assert main(["reject", "r1", "--gate", "scope", "--by", "ana", "--runs-dir", str(runs)]) == 1

    assert "needs a note" in capsys.readouterr().err


def test_missing_run_is_a_clean_error(tmp_path, capsys):
    assert main(["status", "nope", "--runs-dir", str(tmp_path)]) == 1

    assert "run not found" in capsys.readouterr().err


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "tests/components/ui").mkdir(parents=True, exist_ok=True)
    (repo / "package.json").write_text('{"name": "app"}')
    (repo / "tests/components/ui/UiBase.ts").write_text("export class UiBase {}")
    return repo


def test_select_then_plan_then_approve_offline(tmp_path, capsys):
    runs = run_demo(tmp_path)
    capsys.readouterr()

    assert main(
        ["approve", "r1", "--gate", "scope", "--by", "ana", "--note", "resolved",
         "--runs-dir", str(runs)]
    ) == 0
    capsys.readouterr()
    assert main(
        ["select", "r1", "--scenarios", "SC-1, SC-3", "--by", "ana",
         "--runs-dir", str(runs)]
    ) == 0
    assert "selected SC-1, SC-3" in capsys.readouterr().out

    repo = make_repo(tmp_path)
    assert main(
        ["plan", "r1", "--repo", str(repo), "--fake", "--runs-dir", str(runs)]
    ) == 0
    plan_out = capsys.readouterr().out
    assert "test plan:   2 cases" in plan_out
    assert "TC-1 [SC-1]" in plan_out
    assert "TC-2 [SC-3]" in plan_out

    assert main(
        ["approve", "r1", "--gate", "test_plan", "--by", "ana", "--runs-dir", str(runs)]
    ) == 0
    assert "test_plan gate approved" in capsys.readouterr().out
    assert main(["status", "r1", "--runs-dir", str(runs)]) == 0
    status_out = capsys.readouterr().out
    assert "status:  test_plan_approved" in status_out
    assert "selected:    SC-1, SC-3 by ana" in status_out


def test_plan_before_selection_is_a_clean_error(tmp_path, capsys):
    runs = run_demo(tmp_path)
    capsys.readouterr()
    assert main(
        ["approve", "r1", "--gate", "scope", "--by", "ana", "--note", "resolved",
         "--runs-dir", str(runs)]
    ) == 0
    capsys.readouterr()

    repo = make_repo(tmp_path)
    assert main(
        ["plan", "r1", "--repo", str(repo), "--fake", "--runs-dir", str(runs)]
    ) == 1

    assert "not scenarios_selected" in capsys.readouterr().err


def approved_plan(tmp_path: Path) -> Path:
    runs = run_demo(tmp_path)
    assert main(
        ["approve", "r1", "--gate", "scope", "--by", "ana", "--note", "resolved",
         "--runs-dir", str(runs)]
    ) == 0
    assert main(
        ["select", "r1", "--scenarios", "SC-1, SC-3", "--by", "ana",
         "--runs-dir", str(runs)]
    ) == 0
    repo = make_repo(tmp_path)
    assert main(
        ["plan", "r1", "--repo", str(repo), "--fake", "--runs-dir", str(runs)]
    ) == 0
    assert main(
        ["approve", "r1", "--gate", "test_plan", "--by", "ana", "--runs-dir", str(runs)]
    ) == 0
    return runs


def test_generate_then_approve_diff_offline(tmp_path, capsys):
    runs = approved_plan(tmp_path)
    capsys.readouterr()
    repo = make_repo(tmp_path)

    assert main(
        ["generate", "r1", "--repo", str(repo), "--fake", "--runs-dir", str(runs)]
    ) == 0
    out = capsys.readouterr().out
    assert "diff:        2 new files" in out
    assert "tests/e2e/generated/tc-1.test.ts — cases TC-1" in out
    assert "diff.patch" in out
    assert (runs / "r1" / "diff.patch").exists()

    assert main(
        ["approve", "r1", "--gate", "diff", "--by", "ana", "--runs-dir", str(runs)]
    ) == 0
    assert "diff gate approved by ana" in capsys.readouterr().out

    assert main(["status", "r1", "--runs-dir", str(runs)]) == 0
    status_out = capsys.readouterr().out
    assert "status:  diff_approved" in status_out
    assert "gate:    diff = approved by ana" in status_out
    assert "tests/e2e/generated/tc-2.test.ts" in status_out


def test_generate_before_plan_approval_is_a_clean_error(tmp_path, capsys):
    runs = run_demo(tmp_path)
    capsys.readouterr()
    assert main(
        ["approve", "r1", "--gate", "scope", "--by", "ana", "--note", "resolved",
         "--runs-dir", str(runs)]
    ) == 0
    capsys.readouterr()
    repo = make_repo(tmp_path)

    assert main(
        ["generate", "r1", "--repo", str(repo), "--fake", "--runs-dir", str(runs)]
    ) == 1

    assert "not test_plan_approved" in capsys.readouterr().err


def test_apply_writes_the_approved_diff(tmp_path, capsys):
    runs = approved_plan(tmp_path)
    capsys.readouterr()
    repo = make_repo(tmp_path)
    assert main(
        ["generate", "r1", "--repo", str(repo), "--fake", "--runs-dir", str(runs)]
    ) == 0
    assert main(
        ["approve", "r1", "--gate", "diff", "--by", "ana", "--runs-dir", str(runs)]
    ) == 0
    capsys.readouterr()

    assert main(
        ["apply", "r1", "--repo", str(repo), "--runs-dir", str(runs)]
    ) == 0
    out = capsys.readouterr().out
    assert "applied:     2 new files" in out
    assert "tests/e2e/generated/tc-1.test.ts" in out
    assert (repo / "tests/e2e/generated/tc-1.test.ts").exists()
    assert (repo / "tests/e2e/generated/tc-2.test.ts").exists()

    assert main(["status", "r1", "--runs-dir", str(runs)]) == 0
    status_out = capsys.readouterr().out
    assert "status:  applied" in status_out
    assert "stage:   apply" in status_out
    assert "applied:     2 new files" in status_out


def test_apply_before_diff_approval_is_a_clean_error(tmp_path, capsys):
    runs = approved_plan(tmp_path)
    capsys.readouterr()
    repo = make_repo(tmp_path)
    assert main(
        ["generate", "r1", "--repo", str(repo), "--fake", "--runs-dir", str(runs)]
    ) == 0
    capsys.readouterr()

    assert main(
        ["apply", "r1", "--repo", str(repo), "--runs-dir", str(runs)]
    ) == 1

    assert "not diff_approved" in capsys.readouterr().err
    assert not (repo / "tests/e2e/generated/tc-1.test.ts").exists()


def applied_demo(tmp_path):
    runs = approved_plan(tmp_path)
    repo = make_repo(tmp_path)
    assert main(
        ["generate", "r1", "--repo", str(repo), "--fake", "--runs-dir", str(runs)]
    ) == 0
    assert main(
        ["approve", "r1", "--gate", "diff", "--by", "ana", "--runs-dir", str(runs)]
    ) == 0
    assert main(
        ["apply", "r1", "--repo", str(repo), "--runs-dir", str(runs)]
    ) == 0
    return runs, repo


def test_execute_records_the_run_offline(tmp_path, capsys, monkeypatch):
    from agentic_qa.execute import CommandOutput

    class FakeRunner:
        def __init__(self):
            self.argv = None

        def run(self, argv, cwd, timeout):
            self.argv = argv
            return CommandOutput(0, "2 passed (1.5s)\n", "")

    monkeypatch.setattr("agentic_qa.execute.SubprocessRunner", FakeRunner)
    runs, repo = applied_demo(tmp_path)
    capsys.readouterr()

    assert main(
        ["execute", "r1", "--repo", str(repo), "--runs-dir", str(runs)]
    ) == 0
    out = capsys.readouterr().out
    assert "execution:   passed (exit 0," in out
    assert "tests/e2e/generated/tc-1.test.ts" in out
    assert (runs / "r1" / "execution.json").exists()
    assert (runs / "r1" / "execution_stdout.txt").read_text() == "2 passed (1.5s)\n"

    assert main(["status", "r1", "--runs-dir", str(runs)]) == 0
    status_out = capsys.readouterr().out
    assert "status:  executed" in status_out
    assert "stage:   execute" in status_out
    assert "execution:   passed (exit 0," in status_out


def test_execute_before_apply_is_a_clean_error(tmp_path, capsys):
    runs = approved_plan(tmp_path)
    repo = make_repo(tmp_path)
    assert main(
        ["generate", "r1", "--repo", str(repo), "--fake", "--runs-dir", str(runs)]
    ) == 0
    assert main(
        ["approve", "r1", "--gate", "diff", "--by", "ana", "--runs-dir", str(runs)]
    ) == 0
    capsys.readouterr()

    assert main(
        ["execute", "r1", "--repo", str(repo), "--runs-dir", str(runs)]
    ) == 1

    assert "not applied" in capsys.readouterr().err


def executed_demo(tmp_path, monkeypatch, exit_code=1, stdout="", stderr="Error: boom\n"):
    from agentic_qa.execute import CommandOutput

    class FakeRunner:
        def run(self, argv, cwd, timeout):
            return CommandOutput(exit_code, stdout, stderr)

    monkeypatch.setattr("agentic_qa.execute.SubprocessRunner", FakeRunner)
    runs, repo = applied_demo(tmp_path)
    assert main(
        ["execute", "r1", "--repo", str(repo), "--runs-dir", str(runs)]
    ) == 0
    return runs, repo


def test_diagnose_after_a_failed_execution_offline(tmp_path, capsys, monkeypatch):
    runs, _ = executed_demo(tmp_path, monkeypatch, exit_code=1)
    execute_out = capsys.readouterr().out
    assert "next: diagnose the failure with" in execute_out
    assert "qa diagnose r1" in execute_out

    assert main(["diagnose", "r1", "--fake", "--runs-dir", str(runs)]) == 0
    out = capsys.readouterr().out
    assert "diagnosis:   1 findings" in out
    assert "[product_bug]" in out
    assert 'evidence: "Error: boom"' in out
    assert (runs / "r1" / "failure_analysis.json").exists()

    assert main(["status", "r1", "--runs-dir", str(runs)]) == 0
    status_out = capsys.readouterr().out
    assert "status:  awaiting_failure_analysis_approval" in status_out
    assert "stage:   diagnose" in status_out
    assert "failure_analysis = pending" in status_out

    assert main(
        ["approve", "r1", "--gate", "failure_analysis", "--by", "ana",
         "--runs-dir", str(runs)]
    ) == 0
    assert "failure_analysis gate approved by ana" in capsys.readouterr().out


def test_diagnose_after_a_passing_execution_is_a_clean_error(
    tmp_path, capsys, monkeypatch
):
    runs, _ = executed_demo(tmp_path, monkeypatch, exit_code=0, stderr="")
    execute_out = capsys.readouterr().out
    assert "write the final report" in execute_out

    assert main(["diagnose", "r1", "--fake", "--runs-dir", str(runs)]) == 1

    assert "there is nothing to diagnose" in capsys.readouterr().err
    assert not (runs / "r1" / "failure_analysis.json").exists()


def test_diagnose_before_execute_is_a_clean_error(tmp_path, capsys):
    runs, _ = applied_demo(tmp_path)
    capsys.readouterr()

    assert main(["diagnose", "r1", "--fake", "--runs-dir", str(runs)]) == 1

    assert "not executed" in capsys.readouterr().err
    assert not (runs / "r1" / "failure_analysis.json").exists()


def test_patch_and_report_after_an_approved_diagnosis_offline(
    tmp_path, capsys, monkeypatch
):
    runs, repo = executed_demo(tmp_path, monkeypatch, exit_code=1)
    assert main(["diagnose", "r1", "--fake", "--runs-dir", str(runs)]) == 0
    assert main(
        ["approve", "r1", "--gate", "failure_analysis", "--by", "ana",
         "--runs-dir", str(runs)]
    ) == 0
    capsys.readouterr()

    spec = repo / "tests/e2e/generated/tc-1.test.ts"
    before = spec.read_text()
    assert main(
        ["patch", "r1", "--repo", str(repo), "--fake", "--runs-dir", str(runs)]
    ) == 0
    out = capsys.readouterr().out
    assert "patch:       1 files proposed (not written)" in out
    assert "tests/e2e/generated/tc-1.test.ts" in out
    assert "next: review the patch, then" in out
    assert "qa approve r1 --gate patch" in out
    assert (runs / "r1" / "patch.json").exists()
    assert (runs / "r1" / "patch.diff").exists()
    assert (runs / "r1" / "repo_context_patch.json").exists()
    assert spec.read_text() == before

    assert main(["status", "r1", "--runs-dir", str(runs)]) == 0
    status_out = capsys.readouterr().out
    assert "status:  awaiting_patch_approval" in status_out
    assert "stage:   patch" in status_out
    assert "patch = pending" in status_out

    assert main(
        ["approve", "r1", "--gate", "patch", "--by", "ana",
         "--runs-dir", str(runs)]
    ) == 0
    assert "patch gate approved by ana" in capsys.readouterr().out

    assert main(["report", "r1", "--runs-dir", str(runs)]) == 0
    report_out = capsys.readouterr().out
    assert "report:" in report_out
    report_path = runs / "r1" / "report.md"
    assert "report.md" in report_out
    text = report_path.read_text()
    assert "# Run r1" in text
    assert "`patch_approved`" in text
    assert "## Diagnosis" in text
    assert "## Patch" in text
    assert "See `patch.diff` for the exact diff." in text
    assert "`patch`: **approved** by ana" in text


def test_patch_before_diagnosis_approval_is_a_clean_error(
    tmp_path, capsys, monkeypatch
):
    runs, repo = executed_demo(tmp_path, monkeypatch, exit_code=1)
    assert main(["diagnose", "r1", "--fake", "--runs-dir", str(runs)]) == 0
    capsys.readouterr()

    assert main(
        ["patch", "r1", "--repo", str(repo), "--fake", "--runs-dir", str(runs)]
    ) == 1

    assert "not failure_analysis_approved" in capsys.readouterr().err
    assert not (runs / "r1" / "patch.json").exists()


def test_patch_requires_a_repository(tmp_path, capsys, monkeypatch):
    runs, _ = executed_demo(tmp_path, monkeypatch, exit_code=1)
    assert main(["diagnose", "r1", "--fake", "--runs-dir", str(runs)]) == 0
    assert main(
        ["approve", "r1", "--gate", "failure_analysis", "--by", "ana",
         "--runs-dir", str(runs)]
    ) == 0
    monkeypatch.delenv("QA_REPO_PATH", raising=False)
    capsys.readouterr()

    assert main(["patch", "r1", "--fake", "--runs-dir", str(runs)]) == 1

    assert "pass --repo or set QA_REPO_PATH" in capsys.readouterr().err


def test_report_after_a_passing_execution_offline(tmp_path, capsys, monkeypatch):
    runs, _ = executed_demo(tmp_path, monkeypatch, exit_code=0, stderr="")
    capsys.readouterr()

    assert main(["report", "r1", "--runs-dir", str(runs)]) == 0

    out = capsys.readouterr().out
    assert "report:" in out
    text = (runs / "r1" / "report.md").read_text()
    assert "`executed`" in text
    assert "Verdict: **passed**" in text
    assert "no diagnosis or patch was needed" in text


def test_report_before_the_workflow_finishes_is_a_clean_error(
    tmp_path, capsys, monkeypatch
):
    runs, _ = executed_demo(tmp_path, monkeypatch, exit_code=1)
    capsys.readouterr()

    assert main(["report", "r1", "--runs-dir", str(runs)]) == 1

    assert "diagnose it" in capsys.readouterr().err
    assert not (runs / "r1" / "report.md").exists()
