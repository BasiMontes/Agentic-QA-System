from pathlib import Path

import pytest

from agentic_qa.repo import RepoError, RepoReader


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "tests/components/ui").mkdir(parents=True)
    (repo / "tests/e2e").mkdir()
    (repo / "node_modules/pkg").mkdir(parents=True)
    (repo / "package.json").write_text('{"name": "app"}')
    (repo / "playwright.config.ts").write_text("export default {}")
    (repo / "tests/components/ui/UiBase.ts").write_text("export class UiBase {}")
    (repo / "tests/e2e/menu.test.ts").write_text("test('menu', () => {})")
    (repo / "node_modules/pkg/index.ts").write_text("ignored")
    (repo / "secret.txt").write_text("not allowed")
    (repo / ".env").write_text("SECRET=1")
    return repo


def test_files_are_allowlisted_and_ignore_dependencies(tmp_path):
    reader = RepoReader(make_repo(tmp_path))

    files = reader.files()

    assert "package.json" in files
    assert "tests/components/ui/UiBase.ts" in files
    assert "tests/e2e/menu.test.ts" in files
    assert not any("node_modules" in path for path in files)
    assert "secret.txt" not in files
    assert ".env" not in files


def test_read_rejects_traversal_and_absolute_paths(tmp_path):
    reader = RepoReader(make_repo(tmp_path))

    for path in ("../outside.ts", "/etc/passwd", "tests/../../outside.ts"):
        with pytest.raises(RepoError, match="invalid repository path"):
            reader.read(path)


def test_read_rejects_disallowed_types_and_missing_files(tmp_path):
    reader = RepoReader(make_repo(tmp_path))

    with pytest.raises(RepoError, match="file type not allowed"):
        reader.read("secret.txt")
    with pytest.raises(RepoError, match="file not found"):
        reader.read("tests/components/ui/Missing.ts")


def test_symlink_cannot_escape_the_repository(tmp_path):
    repo = make_repo(tmp_path)
    outside = tmp_path / "outside.ts"
    outside.write_text("export const stolen = true")
    (repo / "tests/components/ui/Linked.ts").symlink_to(outside)

    reader = RepoReader(repo)

    assert "tests/components/ui/Linked.ts" not in reader.files()
    with pytest.raises(RepoError, match="escapes the repository"):
        reader.read("tests/components/ui/Linked.ts")


def test_framework_context_prioritises_config_then_components(tmp_path):
    reader = RepoReader(make_repo(tmp_path))

    bundle = reader.framework_context()

    assert bundle.context.files[0] == "package.json"
    assert "tests/components/ui/UiBase.ts" in bundle.context.files
    assert bundle.context.total_chars > 0
    assert "### FILE: package.json" in bundle.content


def test_budget_and_per_file_truncation_are_recorded(tmp_path):
    reader = RepoReader(
        make_repo(tmp_path), max_file_chars=5, budget_chars=90, spec_file_limit=1
    )

    bundle = reader.framework_context()

    assert bundle.context.truncated
    assert bundle.context.total_chars <= 90
    assert len(bundle.context.files) < len(reader.files())


def test_empty_repository_is_refused(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()

    with pytest.raises(RepoError, match="no framework files"):
        RepoReader(empty).framework_context()


def test_missing_root_is_refused(tmp_path):
    with pytest.raises(RepoError, match="repository not found"):
        RepoReader(tmp_path / "nope")


def test_validate_new_path_accepts_a_new_spec(tmp_path):
    repo = make_repo(tmp_path)

    reader = RepoReader(repo)

    assert (
        reader.validate_new_path("tests/e2e/menu/generated.test.ts")
        == "tests/e2e/menu/generated.test.ts"
    )


def test_validate_new_path_rejects_existing_files(tmp_path):
    reader = RepoReader(make_repo(tmp_path))

    with pytest.raises(RepoError, match="already exists"):
        reader.validate_new_path("tests/e2e/menu.test.ts")


def test_validate_new_path_rejects_escapes_and_disallowed_types(tmp_path):
    reader = RepoReader(make_repo(tmp_path))

    with pytest.raises(RepoError, match="invalid repository path"):
        reader.validate_new_path("../outside.test.ts")
    with pytest.raises(RepoError, match="file type not allowed"):
        reader.validate_new_path("tests/e2e/generated.txt")


def test_profile_api_is_prioritised_over_the_budget(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "tests/components/api").mkdir(parents=True)
    (repo / "tests/components/api/ProfilesApi.ts").write_text(
        "export class ProfilesApi {}\n"
    )
    reader = RepoReader(repo, budget_chars=1_000)

    bundle = reader.framework_context()

    assert "tests/components/api/ProfilesApi.ts" in bundle.context.files
