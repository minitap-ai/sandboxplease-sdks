import subprocess
from pathlib import Path

import pytest
import release_gate


@pytest.mark.parametrize(
    ("version", "level", "expected"),
    [
        ("1.4.2", "major", "2.0.0"),
        ("1.4.2", "minor", "1.5.0"),
        ("1.4.2", "none", "1.4.2"),
        ("0.3.1", "major", "0.4.0"),
        ("0.3.1", "minor", "0.3.2"),
    ],
)
def test_bump_follows_semver_and_shifts_down_below_1_0(version: str, level: str, expected: str):
    assert release_gate.bump(version, level) == expected


def test_a_removed_or_edited_report_line_is_breaking_and_an_added_one_is_not():
    before = "class Ports\n  url(port: int): str\n"
    assert release_gate.report_change(before, before + "  close(): void\n") == "minor"
    assert release_gate.report_change(before, "class Ports\n  url(port: number): str\n") == "major"
    assert release_gate.report_change(before, before) == "none"
    versioned = before + 'export const VERSION = "0.3.0";\n'
    assert release_gate.report_change(versioned, versioned.replace("0.3.0", "0.3.1")) == "none"


def write_repo(root: Path, ts: str, py: str) -> None:
    (root / "typescript/src").mkdir(parents=True, exist_ok=True)
    (root / "python/src").mkdir(parents=True, exist_ok=True)
    (root / "typescript/package.json").write_text(f'{{"version": "{ts}"}}')
    (root / "typescript/src/version.ts").write_text(f'export const VERSION = "{ts}";\n')
    (root / "python/pyproject.toml").write_text(f'[project]\nversion = "{py}"\n')


def commit(root: Path) -> None:
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c"], cwd=root, check=True)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    write_repo(tmp_path, "0.1.0", "0.1.0")
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n")
    commit(tmp_path)
    monkeypatch.setattr(release_gate, "ROOT", tmp_path)
    monkeypatch.delenv("SKIP_CHANGELOG", raising=False)
    return tmp_path


def test_a_source_change_needs_a_changelog_entry_unless_the_pr_opts_out(repo: Path, monkeypatch: pytest.MonkeyPatch):
    (repo / "python/src/client.py").write_text("x = 1\n")
    commit(repo)

    errors = release_gate.check("HEAD~1")
    assert len(errors) == 1 and "CHANGELOG.md" in errors[0]

    monkeypatch.setenv("SKIP_CHANGELOG", "1")
    assert release_gate.check("HEAD~1") == []


def test_both_sdks_must_carry_the_same_version(repo: Path):
    write_repo(repo, "0.2.0", "0.1.0")
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n- New thing.\n")
    commit(repo)

    errors = release_gate.check("HEAD~1")
    assert len(errors) == 1 and "python/pyproject.toml 0.1.0" in errors[0]


def test_prepare_sets_one_version_and_dates_the_unreleased_entries(repo: Path):
    (repo / "typescript/package.json").write_text(
        '{\n  "name": "sandboxplease",\n  "version": "0.1.0",\n  "private": true\n}\n'
    )
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## Unreleased\n\n- New thing.\n\n## 0.1.0 (2026-01-01)\n\n- First.\n"
    )

    release_gate.prepare("0.2.0")

    assert set(release_gate.versions().values()) == {"0.2.0"}
    changelog = (repo / "CHANGELOG.md").read_text()
    assert changelog.startswith("# Changelog\n\n## Unreleased\n\n## 0.2.0 (")
    assert changelog.index("- New thing.") < changelog.index("## 0.1.0")


def test_bump_sets_the_version_the_changes_since_the_last_tag_need(repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(release_gate, "python_breaks", lambda ref: [])
    (repo / "typescript/package.json").write_text('{\n  "name": "sandboxplease",\n  "version": "0.1.0"\n}\n')
    (repo / "typescript/etc").mkdir()
    (repo / "python/etc").mkdir()
    (repo / release_gate.TS_REPORT).write_text("class Sandbox\n")
    (repo / release_gate.PY_REPORT).write_text("class Sandbox\n")
    commit(repo)
    subprocess.run(["git", "tag", "v0.1.0"], cwd=repo, check=True)
    (repo / release_gate.TS_REPORT).write_text("class Sandbox\n  ports(): Ports\n")
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n- Ports.\n")
    commit(repo)
    assert any("make it 0.1.1" in e for e in release_gate.check("HEAD~1"))

    release_gate.set_version(str(release_gate.plan()["next"]))

    assert set(release_gate.versions().values()) == {"0.1.1"}
    assert release_gate.check("HEAD~1") == []


def test_prepare_refuses_a_release_with_an_empty_changelog(repo: Path):
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n## 0.1.0 (2026-01-01)\n")
    with pytest.raises(SystemExit, match="nothing under"):
        release_gate.prepare("0.2.0")


def test_nothing_is_publishable_while_a_publication_marker_or_a_version_mismatch_remains(repo: Path):
    (repo / "typescript/package.json").write_text('{"version": "0.1.0", "private": true}')
    (repo / "python/pyproject.toml").write_text(
        '[project]\nversion = "0.1.0"\nclassifiers = ["Private :: Do Not Upload"]\n'
    )
    errors = release_gate.publishable("v0.1.0")
    assert len(errors) == 2 and all("private" in e for e in errors)

    write_repo(repo, "0.1.0", "0.1.0")
    assert release_gate.publishable("v0.1.0") == []
    assert release_gate.publishable("v0.2.0") == [
        f"{path} is 0.1.0, the tag is v0.2.0." for path in release_gate.VERSION_FILES
    ]


def test_a_lock_recording_another_sdk_version_blocks_the_pr_and_the_tag_until_the_version_is_set(repo: Path):
    lock = repo / "examples/python/uv.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text('[[package]]\nname = "sandboxplease"\nversion = "0.0.9"\nsource = { editable = "../../python" }\n')
    commit(repo)

    assert any("examples/python/uv.lock 0.0.9" in e for e in release_gate.check("HEAD~1"))
    assert release_gate.publishable("v0.1.0") == ["examples/python/uv.lock is 0.0.9, the tag is v0.1.0."]

    release_gate.set_version("0.1.0")

    assert 'version = "0.1.0"\nsource = { editable' in lock.read_text()
    assert release_gate.publishable("v0.1.0") == []
