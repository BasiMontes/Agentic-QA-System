"""Stage 6: execute the applied specs and record what actually happened.

Execution is a fixed command, not a model decision: `npx playwright test` with
the applied paths. The run is accepted only when the repository root matches the
apply artifact and every applied file still has its recorded SHA-256, so the
result belongs to the code this workflow wrote.
"""

from __future__ import annotations

import hashlib
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from .artifacts import RunStore
from .models import ExecutionResult
from .repo import RepoReader

PLAYWRIGHT_TIMEOUT_SECONDS = 900.0
TIMEOUT_EXIT_CODE = 124


class ExecuteError(RuntimeError):
    pass


@dataclass(frozen=True)
class CommandOutput:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False


class CommandRunner(Protocol):
    def run(self, argv: list[str], cwd: Path, timeout: float) -> CommandOutput: ...


def _as_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


class SubprocessRunner:
    def run(self, argv: list[str], cwd: Path, timeout: float) -> CommandOutput:
        try:
            completed = subprocess.run(
                argv,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            return CommandOutput(
                exit_code=TIMEOUT_EXIT_CODE,
                stdout=_as_text(exc.stdout),
                stderr=_as_text(exc.stderr),
                timed_out=True,
            )
        return CommandOutput(
            exit_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )


def _applied_paths(store: RunStore, reader: RepoReader) -> list[str]:
    applied = store.apply_result()
    if Path(applied.repo).resolve() != reader.root:
        raise ExecuteError(
            f"the run was applied to {applied.repo}, not to {reader.root}"
        )
    paths: list[str] = []
    for file in applied.files:
        target = reader.root / file.path
        if not target.is_file():
            raise ExecuteError(f"applied file is missing: {file.path}")
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        if digest != file.sha256:
            raise ExecuteError(f"applied file changed since apply: {file.path}")
        paths.append(file.path)
    return paths


def execute_applied(
    store: RunStore,
    reader: RepoReader,
    runner: CommandRunner | None = None,
    *,
    timeout: float = PLAYWRIGHT_TIMEOUT_SECONDS,
) -> ExecutionResult:
    record = store.record()
    if record.status != "applied":
        raise ExecuteError(f"run {store.run_id} is {record.status}, not applied")

    paths = _applied_paths(store, reader)
    argv = ["npx", "playwright", "test", *paths]
    started_at = datetime.now(timezone.utc)
    started = time.perf_counter()
    try:
        output = (runner or SubprocessRunner()).run(argv, reader.root, timeout)
    except OSError as exc:
        store.save_execution_logs("", str(exc))
        store.fail(f"could not run Playwright: {exc}", record.calls, stage="execute")
        raise ExecuteError(f"could not run Playwright: {exc}") from exc
    duration_ms = int((time.perf_counter() - started) * 1000)
    finished_at = datetime.now(timezone.utc)

    store.save_execution_logs(output.stdout, output.stderr)
    result = ExecutionResult(
        repo=str(reader.root),
        command=argv,
        paths=paths,
        started_at=started_at,
        finished_at=finished_at,
        duration_ms=duration_ms,
        exit_code=output.exit_code,
        timed_out=output.timed_out,
        passed=output.exit_code == 0 and not output.timed_out,
    )
    store.complete_execution(result)
    return result
