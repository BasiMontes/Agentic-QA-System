"""Preflight shared by stages that act on an applied run.

The repository must still be the one apply wrote, and every applied file must
still match the recorded SHA-256. Otherwise the artifact would describe code
that no longer exists.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from .artifacts import RunStore
from .repo import RepoReader


class PreflightError(RuntimeError):
    pass


def verified_applied_paths(store: RunStore, reader: RepoReader) -> list[str]:
    applied = store.apply_result()
    if Path(applied.repo).resolve() != reader.root:
        raise PreflightError(
            f"the run was applied to {applied.repo}, not to {reader.root}"
        )
    paths: list[str] = []
    for file in applied.files:
        target = reader.root / file.path
        if not target.is_file():
            raise PreflightError(f"applied file is missing: {file.path}")
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        if digest != file.sha256:
            raise PreflightError(f"applied file changed since apply: {file.path}")
        paths.append(file.path)
    return paths
