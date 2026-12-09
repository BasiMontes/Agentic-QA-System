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
        ["approve", "r1", "--by", "ana", "--note", "traces included", "--runs-dir", str(runs)]
    ) == 0

    assert "scope gate approved by ana" in capsys.readouterr().out
    assert main(["status", "r1", "--runs-dir", str(runs)]) == 0
    out = capsys.readouterr().out
    assert "status:  scope_approved" in out
    assert "gate:    scope = approved by ana" in out


def test_approval_without_a_note_is_refused_when_ambiguities_block(tmp_path, capsys):
    runs = run_demo(tmp_path)
    capsys.readouterr()

    assert main(["approve", "r1", "--by", "ana", "--runs-dir", str(runs)]) == 1

    assert "blocking ambiguities" in capsys.readouterr().err


def test_rejection_needs_a_note(tmp_path, capsys):
    runs = run_demo(tmp_path)
    capsys.readouterr()

    assert main(["reject", "r1", "--by", "ana", "--runs-dir", str(runs)]) == 1

    assert "needs a note" in capsys.readouterr().err


def test_missing_run_is_a_clean_error(tmp_path, capsys):
    assert main(["status", "nope", "--runs-dir", str(tmp_path)]) == 1

    assert "run not found" in capsys.readouterr().err
