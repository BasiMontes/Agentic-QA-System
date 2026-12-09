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
    (repo / "tests/components/ui").mkdir(parents=True)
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
