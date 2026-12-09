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
from .artifacts import GateError, RunStore, RunStoreError
from .demo import demo_analysis_json
from .llm import ModelClient, ModelError, ModelResponse, OpenAICompatibleClient

DEFAULT_RUNS_DIR = Path("runs")


class _DemoClient:
    provider = "offline-demo"
    model = "canned"

    def complete_json(self, system: str, user: str) -> ModelResponse:
        return ModelResponse(text=demo_analysis_json())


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

    status_cmd = sub.add_parser("status", help="show a run and its gates")
    status_cmd.add_argument("run_id")
    status_cmd.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    status_cmd.set_defaults(func=_cmd_status)

    for name, func in (("approve", _cmd_approve), ("reject", _cmd_reject)):
        gate_cmd = sub.add_parser(name, help=f"{name} the scope gate")
        gate_cmd.add_argument("run_id")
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
        print(f'  qa approve {store.run_id} --by <your-name> --note "<resolution>"')
    else:
        print(f"  qa approve {store.run_id} --by <your-name>")
    print("or")
    print(f'  qa reject {store.run_id} --by <your-name> --note "<reason>"')
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    store = RunStore.load(args.runs_dir, args.run_id)
    _print_record(store)
    if store.path("analysis.json").exists():
        print()
        _print_analysis(store)
    return 0


def _decision(args: argparse.Namespace, approved: bool) -> int:
    store = RunStore.load(args.runs_dir, args.run_id)
    decision = store.decide(
        "scope", approved=approved, decided_by=args.by, note=args.note
    )
    print(f"run {store.run_id}: scope gate {decision.status} by {decision.decided_by}")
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
    except (RunStoreError, GateError, AnalyzeError, ModelError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
