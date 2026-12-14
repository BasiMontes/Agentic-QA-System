"""Read-only access to the repository under test.

The reader has no write API. Paths are resolved and checked against the root,
so neither `..` nor a symlink can escape the sandbox. The plan stage cites only
files that this class actually returned.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .models import RepoContext

ALLOWED_SUFFIXES = frozenset({".ts", ".js", ".json", ".md", ".yaml", ".yml"})
IGNORED_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        "test-results",
        "playwright-report",
        "allure-results",
        "allure-report",
        "coverage",
        "dist",
        "build",
        ".next",
    }
)
PRIORITY_FILES = (
    "package.json",
    "tsconfig.json",
    "playwright.config.ts",
    "kata-manifest.json",
    "config/variables.ts",
    # Profile data (allergens, diet) is read at runtime from this API, so the
    # generator must see it even when the component budget is nearly full.
    "tests/components/api/ProfilesApi.ts",
    "api/schemas/profiles.types.ts",
)
COMPONENT_PREFIX = "tests/components/"
SPEC_PREFIX = "tests/e2e/"
SPEC_FILE_LIMIT = 4
MAX_FILE_CHARS = 12_000
# The profile API and the meal-plan API must both fit in the same bundle: the
# generator reads the profile at runtime and then calls the menu endpoints.
BUDGET_CHARS = 100_000


class RepoError(RuntimeError):
    pass


@dataclass(frozen=True)
class RepoBundle:
    context: RepoContext
    content: str


class RepoReader:
    def __init__(
        self,
        root: Path | str,
        *,
        max_file_chars: int = MAX_FILE_CHARS,
        budget_chars: int = BUDGET_CHARS,
        spec_file_limit: int = SPEC_FILE_LIMIT,
    ) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise RepoError(f"repository not found: {root}")
        self.max_file_chars = max_file_chars
        self.budget_chars = budget_chars
        self.spec_file_limit = spec_file_limit

    def files(self) -> list[str]:
        found: list[str] = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(
                name
                for name in dirnames
                if name not in IGNORED_DIRS and not name.startswith(".")
            )
            for filename in sorted(filenames):
                path = Path(dirpath) / filename
                if path.suffix.lower() not in ALLOWED_SUFFIXES:
                    continue
                try:
                    resolved = path.resolve(strict=True)
                except OSError:
                    continue
                if not resolved.is_relative_to(self.root):
                    continue
                found.append(resolved.relative_to(self.root).as_posix())
        return sorted(set(found))

    def read(self, relative: str) -> str:
        target = self._resolve(relative)
        if not target.is_file():
            raise RepoError(f"file not found: {relative!r}")
        return target.read_text(encoding="utf-8", errors="replace")

    def validate_new_path(self, relative: str) -> str:
        """Accept a repository-relative path only if writing it would be safe.

        This method does not write. It is the single place that decides whether
        a proposed file may live in the repository, so the diff stage and the
        eventual apply step share the same sandbox rules. Missing parent
        directories are allowed; an existing file is not.
        """
        target = self._resolve(relative)
        if target.exists():
            raise RepoError(f"file already exists: {relative!r}")
        return target.relative_to(self.root).as_posix()

    def _resolve(self, relative: str) -> Path:
        pure = PurePosixPath(str(relative).replace("\\", "/"))
        if pure.is_absolute() or ".." in pure.parts or not pure.parts:
            raise RepoError(f"invalid repository path: {relative!r}")
        target = (self.root / Path(*pure.parts)).resolve()
        if not target.is_relative_to(self.root):
            raise RepoError(f"path escapes the repository: {relative!r}")
        if target.suffix.lower() not in ALLOWED_SUFFIXES:
            raise RepoError(f"file type not allowed: {relative!r}")
        return target

    def framework_context(
        self, *, priority_paths: tuple[str, ...] = ()
    ) -> RepoBundle:
        available = set(self.files())
        candidates: list[str] = [
            path for path in priority_paths if path in available
        ]
        candidates += [path for path in PRIORITY_FILES if path in available]
        candidates += sorted(
            path
            for path in available
            if path.startswith(COMPONENT_PREFIX) and path.endswith(".ts")
        )
        candidates += sorted(
            path
            for path in available
            if path.startswith(SPEC_PREFIX) and path.endswith(".ts")
        )[: self.spec_file_limit]

        blocks: list[str] = []
        included: list[str] = []
        truncated: list[str] = []
        total = 0
        for relative in dict.fromkeys(candidates):
            block_text = self.read(relative)
            was_truncated = len(block_text) > self.max_file_chars
            if was_truncated:
                block_text = block_text[: self.max_file_chars] + "\n... [truncated]"
            block = f"### FILE: {relative}\n{block_text}\n"
            if total + len(block) > self.budget_chars:
                continue
            blocks.append(block)
            included.append(relative)
            if was_truncated:
                truncated.append(relative)
            total += len(block)

        if not included:
            raise RepoError(f"no framework files found under {self.root}")
        return RepoBundle(
            context=RepoContext(
                files=included, truncated=truncated, total_chars=total
            ),
            content="\n".join(blocks),
        )
