"""Command line entry point.

The CLI is the workflow's only way in: it creates the run, calls one stage and
prints where the run stopped, which gate is pending and what command unlocks it.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from .analyze import AnalyzeError, analyze
from .apply import ApplyError, apply_diff
from .artifacts import (
    APPLY_FILE,
    DIFF_FILE,
    DIFF_PATCH_FILE,
    EXECUTION_FILE,
    EXECUTION_STDERR_FILE,
    EXECUTION_STDOUT_FILE,
    FAILURE_ANALYSIS_FILE,
    PATCH_DIFF_FILE,
    PATCH_FILE,
    PLAN_FILE,
    REPORT_FILE,
    SELECTION_FILE,
    GateError,
    RunStore,
    RunStoreError,
)
from .demo import (
    demo_analysis_json,
    demo_diagnosis_json,
    demo_diff_json,
    demo_patch_json,
    demo_plan_json,
)
from .diagnose import DiagnoseError, diagnose_failures
from .diff import DiffError, generate_diff
from .execute import ExecuteError, execute_applied
from .llm import ModelClient, ModelError, ModelResponse, OpenAICompatibleClient
from .patch import PatchError, propose_patch
from .plan import PlanError, plan_test_cases
from .repo import RepoError, RepoReader
from .report import ReportError, write_report

DEFAULT_RUNS_DIR = Path("runs")


class _DemoClient:
    provider = "offline-demo"
    model = "canned"

    def complete_json(self, system: str, user: str) -> ModelResponse:
        return ModelResponse(text=demo_analysis_json())


class _DemoPlanClient:
    provider = "offline-demo"
    model = "canned-plan"

    def complete_json(self, system: str, user: str) -> ModelResponse:
        return ModelResponse(text=demo_plan_json(user))


class _DemoDiffClient:
    provider = "offline-demo"
    model = "canned-diff"

    def complete_json(self, system: str, user: str) -> ModelResponse:
        return ModelResponse(text=demo_diff_json(user))


class _DemoDiagnosisClient:
    provider = "offline-demo"
    model = "canned-diagnosis"

    def complete_json(self, system: str, user: str) -> ModelResponse:
        return ModelResponse(text=demo_diagnosis_json(user))


class _DemoPatchClient:
    provider = "offline-demo"
    model = "canned-patch"

    def complete_json(self, system: str, user: str) -> ModelResponse:
        return ModelResponse(text=demo_patch_json(user))


def _env_float(name: str) -> float:
    raw = os.environ.get(name, "0")
    try:
        return float(raw)
    except ValueError as exc:
        raise AnalyzeError(f"{name} must be a number, got {raw!r}") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qa", description="Agentic QA workflow: gated stages, typed artifacts."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    analyze_cmd = sub.add_parser("analyze", help="stage 1: requirement to scenarios")
    analyze_cmd.add_argument("requirement", type=Path, help="Markdown requirement file")
    analyze_cmd.add_argument("--run-id", help="run id (default: timestamp + suffix)")
    analyze_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    analyze_cmd.add_argument(
        "--fake", action="store_true", help="offline demo: canned model output"
    )
    analyze_cmd.set_defaults(func=_cmd_analyze)

    select_cmd = sub.add_parser(
        "select", help="stage 2: choose the scenarios worth automating"
    )
    select_cmd.add_argument("run_id")
    select_cmd.add_argument(
        "--scenarios", required=True, help="comma-separated ids, e.g. SC-1,SC-3"
    )
    select_cmd.add_argument("--by", required=True, help="who makes the decision")
    select_cmd.add_argument("--note", help="why these scenarios and not others")
    select_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    select_cmd.set_defaults(func=_cmd_select)

    plan_cmd = sub.add_parser(
        "plan", help="stage 3: propose a test plan that reuses Project A"
    )
    plan_cmd.add_argument("run_id")
    plan_cmd.add_argument(
        "--repo",
        type=Path,
        help="read-only path to the repository under test (or QA_REPO_PATH)",
    )
    plan_cmd.add_argument(
        "--fake", action="store_true", help="offline demo: canned plan output"
    )
    plan_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    plan_cmd.set_defaults(func=_cmd_plan)

    generate_cmd = sub.add_parser(
        "generate", help="stage 4: propose a Playwright diff for an approved plan"
    )
    generate_cmd.add_argument("run_id")
    generate_cmd.add_argument(
        "--repo",
        type=Path,
        help="read-only path to the repository under test (or QA_REPO_PATH)",
    )
    generate_cmd.add_argument(
        "--fake", action="store_true", help="offline demo: canned diff output"
    )
    generate_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    generate_cmd.set_defaults(func=_cmd_generate)

    apply_cmd = sub.add_parser(
        "apply", help="stage 5: write an approved diff into the repository"
    )
    apply_cmd.add_argument("run_id")
    apply_cmd.add_argument(
        "--repo",
        type=Path,
        help="path to the repository under test (or QA_REPO_PATH)",
    )
    apply_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    apply_cmd.set_defaults(func=_cmd_apply)

    execute_cmd = sub.add_parser(
        "execute", help="stage 6: run the applied specs and record the result"
    )
    execute_cmd.add_argument("run_id")
    execute_cmd.add_argument(
        "--repo",
        type=Path,
        help="path to the repository under test (or QA_REPO_PATH)",
    )
    execute_cmd.add_argument(
        "--timeout",
        type=float,
        default=900.0,
        help="seconds before Playwright is killed (default: 900)",
    )
    execute_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    execute_cmd.set_defaults(func=_cmd_execute)

    diagnose_cmd = sub.add_parser(
        "diagnose", help="stage 7: explain why the execution failed"
    )
    diagnose_cmd.add_argument("run_id")
    diagnose_cmd.add_argument(
        "--fake", action="store_true", help="offline demo: canned diagnosis"
    )
    diagnose_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    diagnose_cmd.set_defaults(func=_cmd_diagnose)

    patch_cmd = sub.add_parser(
        "patch", help="stage 8: propose a patch for the approved diagnosis"
    )
    patch_cmd.add_argument("run_id")
    patch_cmd.add_argument(
        "--repo",
        type=Path,
        help="read-only path to the repository under test (or QA_REPO_PATH)",
    )
    patch_cmd.add_argument(
        "--fake", action="store_true", help="offline demo: canned patch"
    )
    patch_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    patch_cmd.set_defaults(func=_cmd_patch)

    report_cmd = sub.add_parser("report", help="write the final Markdown report")
    report_cmd.add_argument("run_id")
    report_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    report_cmd.set_defaults(func=_cmd_report)

    status_cmd = sub.add_parser("status", help="show a run and its gates")
    status_cmd.add_argument("run_id")
    status_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    status_cmd.set_defaults(func=_cmd_status)

    for name, func in (("approve", _cmd_approve), ("reject", _cmd_reject)):
        gate_cmd = sub.add_parser(name, help=f"{name} a gate")
        gate_cmd.add_argument("run_id")
        gate_cmd.add_argument(
            "--gate",
            required=True,
            choices=("scope", "test_plan", "diff", "failure_analysis", "patch"),
        )
        gate_cmd.add_argument("--by", required=True, help="who makes the decision")
        gate_cmd.add_argument("--note", help="why (required to reject)")
        gate_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
        gate_cmd.set_defaults(func=func)

    return parser


def _print_analysis(store: RunStore) -> None:
    output = store.analysis()
    requirement = output.requirement
    print(f"requirement: {requirement.id} {requirement.title}")
    print(f"criteria:    {', '.join(c.id for c in requirement.acceptance_criteria)}")
    print(f"scenarios:   {len(output.scenarios.scenarios)}")
    for scenario in sorted(output.scenarios.scenarios, key=lambda s: s.rank):
        print(
            f"  {scenario.rank}. {scenario.id} {scenario.title} "
            f"[{scenario.requirement_ref}, {scenario.risk}]"
        )
    for assumption in output.scenarios.assumptions:
        print(f"assumption:  {assumption.id} {assumption.statement}")
    blocking = [a for a in output.scenarios.ambiguities if a.blocking]
    for ambiguity in output.scenarios.ambiguities:
        flag = "BLOCKING" if ambiguity.blocking else ambiguity.impact
        print(f"ambiguity:   {ambiguity.id} ({flag}) {ambiguity.question}")
    if blocking:
        print("resolve the blocking ambiguities before approving the scope.")


def _print_plan(store: RunStore) -> None:
    plan = store.plan()
    print(f"test plan:   {len(plan.cases)} cases")
    for case in plan.cases:
        files = ", ".join(case.framework_files)
        print(f"  {case.id} [{case.scenario_ref}] {case.title} — {files}")
    for question in plan.open_questions:
        print(f"open question: {question}")


def _print_diff(store: RunStore) -> None:
    diff = store.diff()
    print(f"diff:        {len(diff.files)} new files")
    for file in diff.files:
        print(f"  {file.path} — cases {', '.join(file.case_ids)}")
    print(f"patch:       {store.path(DIFF_PATCH_FILE)}")
    for question in diff.open_questions:
        print(f"open question: {question}")


def _print_apply(store: RunStore) -> None:
    result = store.apply_result()
    print(f"applied:     {len(result.files)} new files in {result.repo}")
    for file in result.files:
        print(f"  {file.path} ({file.bytes} bytes)")


def _print_execution(store: RunStore) -> None:
    result = store.execution()
    if result.timed_out:
        verdict = "timed out"
    else:
        verdict = "passed" if result.passed else "failed"
    print(
        f"execution:   {verdict} "
        f"(exit {result.exit_code}, {result.duration_ms} ms)"
    )
    for path in result.paths:
        print(f"  {path}")
    print(
        f"logs:        {store.path(EXECUTION_STDOUT_FILE)} "
        f"and {store.path(EXECUTION_STDERR_FILE)}"
    )


def _print_failure_analysis(store: RunStore) -> None:
    analysis = store.failure_analysis()
    print(f"diagnosis:   {len(analysis.findings)} findings")
    for finding in analysis.findings:
        print(f"  {finding.test} [{finding.category}] {finding.summary}")
        for line in finding.evidence:
            print(f'    evidence: "{line}"')
    for question in analysis.open_questions:
        print(f"open question: {question}")


def _print_patch(store: RunStore) -> None:
    result = store.patch_result()
    if result.recommendation:
        print("patch:       recommendation only (nothing to write)")
        print(f"  {result.recommendation}")
        return
    print(f"patch:       {len(result.files)} files proposed (not written)")
    for file in result.files:
        print(f"  {file.path} — {file.rationale}")
        print(f"    base sha256 {file.base_sha256[:12]}…")
    print(f"diff:        {store.path(PATCH_DIFF_FILE)}")


def _print_record(store: RunStore) -> None:
    record = store.record()
    tokens = sum(c.prompt_tokens + c.completion_tokens for c in record.calls)
    cost = sum(c.cost_usd for c in record.calls)
    latency = sum(c.latency_ms for c in record.calls)
    print(f"run:     {store.run_id}")
    print(f"stage:   {record.stage}")
    print(f"status:  {record.status}")
    print(
        f"calls:   {len(record.calls)} "
        f"({tokens} tokens, ${cost:.6f}, {latency} ms)"
    )
    if record.error:
        print(f"error:   {record.error}")
    for decision in store.decisions():
        who = f" by {decision.decided_by}" if decision.decided_by else ""
        print(f"gate:    {decision.gate} = {decision.status}{who}")
        if decision.note:
            print(f"         note: {decision.note}")


def _cmd_analyze(args: argparse.Namespace) -> int:
    markdown = args.requirement.read_text(encoding="utf-8")
    client: ModelClient
    client = _DemoClient() if args.fake else OpenAICompatibleClient.from_env()
    store = RunStore.create(args.runs_dir, args.run_id)

    try:
        analyze(
            markdown,
            client,
            store,
            input_price_per_1m=_env_float("QA_PRICE_INPUT_PER_1M"),
            output_price_per_1m=_env_float("QA_PRICE_OUTPUT_PER_1M"),
        )
    except AnalyzeError:
        print(f"run: {store.run_id} failed; artifacts kept in {store.dir}")
        raise

    print(f"run: {store.run_id} ({store.dir})")
    _print_analysis(store)
    print()
    _print_record(store)
    print()
    print("next: review the scenario list, then")
    if any(a.blocking for a in store.analysis().scenarios.ambiguities):
        print(
            f'  qa approve {store.run_id} --gate scope --by <your-name> '
            '--note "<resolution>"'
        )
    else:
        print(f"  qa approve {store.run_id} --gate scope --by <your-name>")
    print("or")
    print(
        f'  qa reject {store.run_id} --gate scope --by <your-name> --note "<reason>"'
    )
    print("after approving the scope, select the scenarios worth automating:")
    print(f"  qa select {store.run_id} --scenarios SC-1,SC-2 --by <your-name>")
    return 0


def _cmd_select(args: argparse.Namespace) -> int:
    store = RunStore.load(args.runs_dir, args.run_id)
    selected = [
        part.strip().upper() for part in args.scenarios.split(",") if part.strip()
    ]
    selection = store.select(selected, decided_by=args.by, note=args.note)
    print(
        f"run {store.run_id}: selected {', '.join(selection.selected)} "
        f"by {selection.decided_by}"
    )
    print("next: propose a test plan with")
    print(f"  qa plan {store.run_id} --repo <path-to-project-a>")
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    repo_path = args.repo
    if repo_path is None:
        env_path = os.environ.get("QA_REPO_PATH")
        if not env_path:
            raise PlanError("pass --repo or set QA_REPO_PATH to the repository under test")
        repo_path = Path(env_path)

    reader = RepoReader(repo_path)
    client: ModelClient
    client = _DemoPlanClient() if args.fake else OpenAICompatibleClient.from_env()
    store = RunStore.load(args.runs_dir, args.run_id)
    if store.record().status != "scenarios_selected":
        raise PlanError(
            f"run {store.run_id} is {store.record().status}, not scenarios_selected"
        )

    try:
        plan_test_cases(
            store,
            reader,
            client,
            input_price_per_1m=_env_float("QA_PRICE_INPUT_PER_1M"),
            output_price_per_1m=_env_float("QA_PRICE_OUTPUT_PER_1M"),
        )
    except PlanError:
        print(f"run: {store.run_id} failed; artifacts kept in {store.dir}")
        raise

    print(f"run: {store.run_id} ({store.dir})")
    _print_plan(store)
    print()
    _print_record(store)
    print()
    print("next: review the plan, then")
    print(f"  qa approve {store.run_id} --gate test_plan --by <your-name>")
    print("or")
    print(
        f'  qa reject {store.run_id} --gate test_plan --by <your-name> '
        '--note "<reason>"'
    )
    print("after approving the plan, propose the Playwright diff:")
    print(f"  qa generate {store.run_id} --repo <path-to-project-a>")
    return 0


def _cmd_generate(args: argparse.Namespace) -> int:
    repo_path = args.repo
    if repo_path is None:
        env_path = os.environ.get("QA_REPO_PATH")
        if not env_path:
            raise DiffError(
                "pass --repo or set QA_REPO_PATH to the repository under test"
            )
        repo_path = Path(env_path)

    reader = RepoReader(repo_path)
    client: ModelClient
    client = _DemoDiffClient() if args.fake else OpenAICompatibleClient.from_env()
    store = RunStore.load(args.runs_dir, args.run_id)
    status = store.record().status
    if status != "test_plan_approved":
        raise DiffError(f"run {store.run_id} is {status}, not test_plan_approved")

    try:
        generate_diff(
            store,
            reader,
            client,
            input_price_per_1m=_env_float("QA_PRICE_INPUT_PER_1M"),
            output_price_per_1m=_env_float("QA_PRICE_OUTPUT_PER_1M"),
        )
    except DiffError:
        print(f"run: {store.run_id} failed; artifacts kept in {store.dir}")
        raise

    print(f"run: {store.run_id} ({store.dir})")
    _print_diff(store)
    print()
    _print_record(store)
    print()
    print("next: review the patch, then")
    print(f"  qa approve {store.run_id} --gate diff --by <your-name>")
    print("or")
    print(
        f'  qa reject {store.run_id} --gate diff --by <your-name> --note "<reason>"'
    )
    print("after approving the diff, write it into the repository:")
    print(f"  qa apply {store.run_id} --repo <path-to-project-a>")
    return 0


def _cmd_apply(args: argparse.Namespace) -> int:
    repo_path = args.repo
    if repo_path is None:
        env_path = os.environ.get("QA_REPO_PATH")
        if not env_path:
            raise ApplyError(
                "pass --repo or set QA_REPO_PATH to the repository under test"
            )
        repo_path = Path(env_path)

    reader = RepoReader(repo_path)
    store = RunStore.load(args.runs_dir, args.run_id)
    try:
        apply_diff(store, reader)
    except ApplyError:
        print(f"run: {store.run_id} failed; artifacts kept in {store.dir}")
        raise

    print(f"run: {store.run_id} ({store.dir})")
    _print_apply(store)
    print()
    _print_record(store)
    print()
    print("after applying the diff, execute the new specs:")
    print(f"  qa execute {store.run_id} --repo <path-to-project-a>")
    return 0


def _cmd_execute(args: argparse.Namespace) -> int:
    repo_path = args.repo
    if repo_path is None:
        env_path = os.environ.get("QA_REPO_PATH")
        if not env_path:
            raise ExecuteError(
                "pass --repo or set QA_REPO_PATH to the repository under test"
            )
        repo_path = Path(env_path)

    reader = RepoReader(repo_path)
    store = RunStore.load(args.runs_dir, args.run_id)
    try:
        result = execute_applied(store, reader, timeout=args.timeout)
    except ExecuteError:
        print(f"run: {store.run_id} failed; artifacts kept in {store.dir}")
        raise

    print(f"run: {store.run_id} ({store.dir})")
    _print_execution(store)
    print()
    _print_record(store)
    print()
    if result.passed:
        print("the execution passed; write the final report with")
        print(f"  qa report {store.run_id}")
    else:
        print("next: diagnose the failure with")
        print(f"  qa diagnose {store.run_id}")
    return 0


def _cmd_diagnose(args: argparse.Namespace) -> int:
    store = RunStore.load(args.runs_dir, args.run_id)
    record = store.record()
    if record.status != "executed":
        try:
            store.retry_diagnosis()
        except GateError as exc:
            raise DiagnoseError(
                f"run {store.run_id} is {record.status}, not executed"
            ) from exc
    if store.execution().passed:
        raise DiagnoseError("the execution passed; there is nothing to diagnose")

    client: ModelClient
    client = _DemoDiagnosisClient() if args.fake else OpenAICompatibleClient.from_env()
    try:
        diagnose_failures(
            store,
            client,
            input_price_per_1m=_env_float("QA_PRICE_INPUT_PER_1M"),
            output_price_per_1m=_env_float("QA_PRICE_OUTPUT_PER_1M"),
        )
    except DiagnoseError:
        print(f"run: {store.run_id} failed; artifacts kept in {store.dir}")
        raise

    print(f"run: {store.run_id} ({store.dir})")
    _print_failure_analysis(store)
    print()
    _print_record(store)
    print()
    print("next: review the diagnosis, then")
    print(f"  qa approve {store.run_id} --gate failure_analysis --by <your-name>")
    print("or")
    print(
        f'  qa reject {store.run_id} --gate failure_analysis --by <your-name> '
        '--note "<reason>"'
    )
    print("after approving the diagnosis, propose a patch:")
    print(f"  qa patch {store.run_id} --repo <path-to-project-a>")
    return 0


def _cmd_patch(args: argparse.Namespace) -> int:
    repo_path = args.repo
    if repo_path is None:
        env_path = os.environ.get("QA_REPO_PATH")
        if not env_path:
            raise PatchError(
                "pass --repo or set QA_REPO_PATH to the repository under test"
            )
        repo_path = Path(env_path)

    store = RunStore.load(args.runs_dir, args.run_id)
    status = store.record().status
    if status != "failure_analysis_approved":
        raise PatchError(
            f"run {store.run_id} is {status}, not failure_analysis_approved"
        )
    if store.execution().passed:
        raise PatchError("the execution passed; there is no failure to patch")

    reader = RepoReader(repo_path)
    client: ModelClient
    client = _DemoPatchClient() if args.fake else OpenAICompatibleClient.from_env()
    try:
        propose_patch(
            store,
            reader,
            client,
            input_price_per_1m=_env_float("QA_PRICE_INPUT_PER_1M"),
            output_price_per_1m=_env_float("QA_PRICE_OUTPUT_PER_1M"),
        )
    except PatchError:
        print(f"run: {store.run_id} failed; artifacts kept in {store.dir}")
        raise

    print(f"run: {store.run_id} ({store.dir})")
    _print_patch(store)
    print()
    _print_record(store)
    print()
    print("next: review the patch, then")
    print(f"  qa approve {store.run_id} --gate patch --by <your-name>")
    print("or")
    print(
        f'  qa reject {store.run_id} --gate patch --by <your-name> '
        '--note "<reason>"'
    )
    print("after the decision, write the final report:")
    print(f"  qa report {store.run_id}")
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    store = RunStore.load(args.runs_dir, args.run_id)
    path = write_report(store)
    print(f"run: {store.run_id}")
    print(f"report: {path}")
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    store = RunStore.load(args.runs_dir, args.run_id)
    _print_record(store)
    if store.path("analysis.json").exists():
        print()
        _print_analysis(store)
    if store.path(SELECTION_FILE).exists():
        selection = store.selection()
        print()
        print(f"selected:    {', '.join(selection.selected)} by {selection.decided_by}")
    if store.path(PLAN_FILE).exists():
        print()
        _print_plan(store)
    if store.path(DIFF_FILE).exists():
        print()
        _print_diff(store)
    if store.path(APPLY_FILE).exists():
        print()
        _print_apply(store)
    if store.path(EXECUTION_FILE).exists():
        print()
        _print_execution(store)
    if store.path(FAILURE_ANALYSIS_FILE).exists():
        print()
        _print_failure_analysis(store)
    if store.path(PATCH_FILE).exists():
        print()
        _print_patch(store)
    if store.path(REPORT_FILE).exists():
        print()
        print(f"report:      {store.path(REPORT_FILE)}")
    return 0


def _decision(args: argparse.Namespace, approved: bool) -> int:
    store = RunStore.load(args.runs_dir, args.run_id)
    decision = store.decide(
        args.gate, approved=approved, decided_by=args.by, note=args.note
    )
    print(
        f"run {store.run_id}: {decision.gate} gate {decision.status} "
        f"by {decision.decided_by}"
    )
    return 0


def _cmd_approve(args: argparse.Namespace) -> int:
    return _decision(args, approved=True)


def _cmd_reject(args: argparse.Namespace) -> int:
    return _decision(args, approved=False)


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (
        RunStoreError,
        GateError,
        AnalyzeError,
        PlanError,
        DiffError,
        ApplyError,
        ExecuteError,
        DiagnoseError,
        PatchError,
        ReportError,
        ModelError,
        RepoError,
        OSError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
