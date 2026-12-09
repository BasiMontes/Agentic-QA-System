"""Stage 5: apply an approved diff to the repository under test.

The diff gate is the permission. Apply writes only the new files recorded in
`diff.json`, after re-checking every path against the same sandbox the reader
uses. Preflight runs before the first write, and a failed write removes the
files already created, so a run never leaves half a proposal on disk.
"""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path

from .artifacts import REPO_CONTEXT_DIFF_FILE, RunStore
from .models import AppliedFile, ApplyResult, RepoContext
from .repo import RepoError, RepoReader


class ApplyError(RuntimeError):
    pass


def _write_new_file(root: Path, relative: str, content: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    try:
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def apply_diff(store: RunStore, reader: RepoReader) -> ApplyResult:
    record = store.record()
    if record.status != "diff_approved":
        raise ApplyError(f"run {store.run_id} is {record.status}, not diff_approved")

    diff = store.diff()
    context_path = store.path(REPO_CONTEXT_DIFF_FILE)
    if not context_path.exists():
        raise ApplyError("this run has no diff-stage repository context")
    context = RepoContext.model_validate_json(context_path.read_text(encoding="utf-8"))
    missing = [path for path in context.files if not (reader.root / path).is_file()]
    if missing:
        raise ApplyError(
            "the repository does not match the one used for the diff; missing: "
            + ", ".join(missing)
        )

    targets: list[tuple[str, str]] = []
    for file in diff.files:
        try:
            relative = reader.validate_new_path(file.path)
        except RepoError as exc:
            raise ApplyError(str(exc)) from exc
        targets.append((relative, file.content))

    written: list[str] = []
    try:
        for relative, content in targets:
            _write_new_file(reader.root, relative, content)
            written.append(relative)
    except OSError as exc:
        for relative in written:
            (reader.root / relative).unlink(missing_ok=True)
        raise ApplyError(f"apply failed and was rolled back: {exc}") from exc

    result = ApplyResult(
        repo=str(reader.root),
        files=[
            AppliedFile(
                path=relative,
                sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
                bytes=len(content.encode("utf-8")),
            )
            for relative, content in targets
        ],
        applied_at=datetime.now(timezone.utc),
    )
    store.complete_apply(result)
    return result
