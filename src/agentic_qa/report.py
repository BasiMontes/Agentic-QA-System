"""Deterministic close-out report for a run. No model, no gate."""

from __future__ import annotations

from pathlib import Path

from .artifacts import (
    APPLY_FILE,
    DIFF_FILE,
    EXECUTION_FILE,
    FAILURE_ANALYSIS_FILE,
    PATCH_FILE,
    PLAN_FILE,
    SELECTION_FILE,
    RunStore,
)

ALLOWED_STATUSES = {
    "executed",
    "failure_analysis_approved",
    "failure_analysis_rejected",
    "patch_approved",
    "patch_rejected",
}


class ReportError(RuntimeError):
    pass


def build_report(store: RunStore) -> str:
    record = store.record()
    if record.status not in ALLOWED_STATUSES:
        raise ReportError(
            f"run {store.run_id} is {record.status}; finish the workflow first"
        )
    if record.status == "executed" and not store.execution().passed:
        raise ReportError(
            "the execution failed; diagnose it before writing the report"
        )

    tokens = sum(call.prompt_tokens + call.completion_tokens for call in record.calls)
    cost = sum(call.cost_usd for call in record.calls)
    latency = sum(call.latency_ms for call in record.calls)

    lines: list[str] = []
    add = lines.append
    add(f"# Run {store.run_id}")
    add("")
    add(f"- Status: `{record.status}`")
    add(f"- Stage: `{record.stage}`")
    add(f"- Created: {record.created_at.isoformat()}")
    add(f"- Updated: {record.updated_at.isoformat()}")
    add(
        f"- Model calls: {len(record.calls)} "
        f"({tokens} tokens, ${cost:.6f}, {latency} ms)"
    )
    if record.error:
        add(f"- Error: {record.error}")
    add("")

    analysis = store.analysis()
    requirement = analysis.requirement
    add("## Requirement")
    add("")
    add(f"**{requirement.id} — {requirement.title}**")
    add("")
    add(requirement.summary)
    add("")
    add("### Acceptance criteria")
    add("")
    for criterion in requirement.acceptance_criteria:
        add(f"- **{criterion.id}**: {criterion.text}")
    add("")

    if store.path(SELECTION_FILE).exists():
        selection = store.selection()
        by_id = {
            scenario.id: scenario for scenario in analysis.scenarios.scenarios
        }
        add("## Scenarios selected")
        add("")
        add(f"Decided by {selection.decided_by}.")
        add("")
        for scenario_id in selection.selected:
            scenario = by_id.get(scenario_id)
            if scenario:
                add(f"- **{scenario.id}**: {scenario.title} ({scenario.type})")
        if selection.note:
            add("")
            add(f"Note: {selection.note}")
        add("")

    if store.path(PLAN_FILE).exists():
        plan = store.plan()
        add("## Test plan")
        add("")
        for case in plan.cases:
            files = ", ".join(case.framework_files)
            add(f"- **{case.id}** [{case.scenario_ref}] {case.title} — {files}")
        for question in plan.open_questions:
            add(f"- Open question: {question}")
        add("")

    if store.path(DIFF_FILE).exists():
        diff = store.diff()
        add("## Proposed specs")
        add("")
        for file in diff.files:
            add(f"- `{file.path}` — cases {', '.join(file.case_ids)}")
        add("")

    if store.path(APPLY_FILE).exists():
        applied = store.apply_result()
        add("## Applied files")
        add("")
        add(f"Repository: `{applied.repo}`")
        add("")
        for file in applied.files:
            add(
                f"- `{file.path}` ({file.bytes} bytes, "
                f"sha256 `{file.sha256[:12]}…`)"
            )
        add("")

    if store.path(EXECUTION_FILE).exists():
        execution = store.execution()
        if execution.timed_out:
            verdict = "timed out"
        else:
            verdict = "passed" if execution.passed else "failed"
        add("## Execution")
        add("")
        add(f"- Verdict: **{verdict}**")
        add(f"- Exit code: {execution.exit_code}")
        add(f"- Timed out: {execution.timed_out}")
        add(f"- Duration: {execution.duration_ms} ms")
        add(f"- Repository: `{execution.repo}`")
        add(f"- Command: `{' '.join(execution.command)}`")
        for path in execution.paths:
            add(f"- Spec: `{path}`")
        add("")

    if store.path(FAILURE_ANALYSIS_FILE).exists():
        diagnosis = store.failure_analysis()
        add("## Diagnosis")
        add("")
        for finding in diagnosis.findings:
            add(f"### `{finding.test}` — {finding.category}")
            add("")
            add(finding.summary)
            add("")
            for line in finding.evidence:
                add(f"> {line}")
            add("")
        for question in diagnosis.open_questions:
            add(f"- Open question: {question}")
        add("")

    if store.path(PATCH_FILE).exists():
        patch = store.patch_result()
        add("## Patch")
        add("")
        add(patch.summary)
        add("")
        if patch.files:
            add("Proposed changes, not written to the repository:")
            add("")
            for file in patch.files:
                add(
                    f"- `{file.path}` — {file.rationale} "
                    f"(base sha256 `{file.base_sha256[:12]}…`)"
                )
            add("")
            add("See `patch.diff` for the exact diff.")
        else:
            add("No patch in this repository. Recommendation:")
            add("")
            add(patch.recommendation or "")
        add("")
        for question in patch.open_questions:
            add(f"- Open question: {question}")
        add("")

    if record.status == "executed":
        add("## Outcome")
        add("")
        add("The execution passed; no diagnosis or patch was needed.")
        add("")

    add("## Gates")
    add("")
    for decision in store.decisions():
        who = f" by {decision.decided_by}" if decision.decided_by else ""
        add(f"- `{decision.gate}`: **{decision.status}**{who}")
        if decision.note:
            add(f"  - Note: {decision.note}")
    add("")

    add("## Artifacts")
    add("")
    for path in sorted(store.dir.iterdir()):
        if path.is_file():
            add(f"- `{path.name}`")
    add("")

    return "\n".join(lines)


def write_report(store: RunStore) -> Path:
    return store.save_report(build_report(store))
