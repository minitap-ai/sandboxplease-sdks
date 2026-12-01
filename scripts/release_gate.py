"""Release gate for both SDKs: one version, a CHANGELOG entry per user-facing change, and a semver bump that
matches how the public API changed since the last release tag.

  python3 scripts/release_gate.py check --base <ref>   CI on a pull request (base = the PR's base commit)
  python3 scripts/release_gate.py plan                 show the next version and change level
  python3 scripts/release_gate.py bump                 set the version the changes since the last release need
  python3 scripts/release_gate.py prepare <x.y.z>      set the version everywhere and date the CHANGELOG entries
  python3 scripts/release_gate.py publishable <tag>    check the tag and publication markers

The public API is read from the checked-in reports, typescript/etc/sandboxplease.api.md and
python/etc/sandboxplease.api.txt; CI separately fails when they do not match the code.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TS_REPORT = "typescript/etc/sandboxplease.api.md"
PY_REPORT = "python/etc/sandboxplease.api.txt"
SOURCES = ("typescript/src/", "python/src/")
LEVELS = ("none", "patch", "minor", "major")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def show(ref: str, path: str) -> str:
    result = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else ""


def changed(ref: str, *paths: str) -> list[str]:
    return [f for f in git("diff", "--name-only", ref, "--", *paths).splitlines() if f]


def last_tag() -> str | None:
    result = subprocess.run(
        ["git", "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*.[0-9]*.[0-9]*"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() or None


def versions() -> dict[str, str]:
    package = json.loads((ROOT / "typescript/package.json").read_text())["version"]
    constant = re.search(r'VERSION = "([^"]+)"', (ROOT / "typescript/src/version.ts").read_text())
    pyproject = re.search(r'^version = "([^"]+)"', (ROOT / "python/pyproject.toml").read_text(), re.M)
    return {
        "typescript/package.json": package,
        "typescript/src/version.ts": constant.group(1) if constant else "?",
        "python/pyproject.toml": pyproject.group(1) if pyproject else "?",
    } | {path: locked_version(path) for path in LOCK_FILES if (ROOT / path).exists()}


def locked_version(path: str) -> str:
    found = re.search(r'^name = "sandboxplease"\nversion = "([^"]+)"', (ROOT / path).read_text(), re.M)
    return found.group(1) if found else "?"


VERSION_LINE = re.compile(r'export const VERSION = "[^"]*";$')


def report_change(old: str, new: str) -> str:
    """'major' when a line of the API report disappeared or changed, 'minor' when lines were only added.

    The version constant is left out: the bump it records is the outcome of this comparison, not an API change.
    """
    old_lines, new_lines = (
        {line for line in report.splitlines() if not VERSION_LINE.match(line)} for report in (old, new)
    )
    if old_lines - new_lines:
        return "major"
    return "minor" if new_lines - old_lines else "none"


def python_breaks(ref: str) -> list[str]:
    result = subprocess.run(
        ["uv", "run", "--project", "python", "griffe", "check", "sandboxplease", "-s", "python/src", "-a", ref],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return [line for line in (result.stdout + result.stderr).splitlines() if ": " in line and "python/src" in line]


def bump(version: str, level: str) -> str:
    """Semver bump. Below 1.0.0 every level shifts down one, as npm's ^0.x ranges and Cargo do."""
    major, minor, patch = (int(p) for p in version.split("-")[0].split("."))
    if major == 0 and level != "none":
        level = {"major": "minor", "minor": "patch", "patch": "patch"}[level]
    if level == "major":
        return f"{major + 1}.0.0"
    if level == "minor":
        return f"{major}.{minor + 1}.0"
    if level == "patch":
        return f"{major}.{minor}.{patch + 1}"
    return version


def change_since(ref: str) -> tuple[str, list[str]]:
    reasons: list[str] = []
    ts = report_change(show(ref, TS_REPORT), (ROOT / TS_REPORT).read_text())
    py = report_change(show(ref, PY_REPORT), (ROOT / PY_REPORT).read_text())
    breaks = python_breaks(ref)
    if ts != "none":
        reasons.append(f"TypeScript API: {'lines removed or changed' if ts == 'major' else 'additions only'}")
    if py != "none":
        reasons.append(f"Python API: {'lines removed or changed' if py == 'major' else 'additions only'}")
    reasons += [f"griffe: {line}" for line in breaks]
    level = max(ts, py, "major" if breaks else "none", key=LEVELS.index)
    if level == "none" and changed(ref, *SOURCES):
        level = "patch"
        reasons.append("source changed, public API unchanged")
    return level, reasons


def plan() -> dict[str, object]:
    tag = last_tag()
    current = versions()["python/pyproject.toml"]
    if tag is None:
        return {"last_tag": None, "level": "first release", "next": current, "current": current, "reasons": []}
    level, reasons = change_since(tag)
    return {"last_tag": tag, "level": level, "next": bump(tag[1:], level), "current": current, "reasons": reasons}


VERSION_FILES = {
    "typescript/package.json": r'^(  "version": ")[^"]+(")',
    "typescript/src/version.ts": r'(VERSION = ")[^"]+(")',
    "python/pyproject.toml": r'^(version = ")[^"]+(")',
}
# uv records the editable SDK's version in these locks, and `uv sync --locked` refuses a lock that disagrees with it.
LOCKED_SDK = r'^(name = "sandboxplease"\nversion = ")[^"]+(")'
LOCK_FILES = ("python/uv.lock", "examples/python/uv.lock")


def set_version(version: str) -> None:
    for path, pattern in VERSION_FILES.items():
        file = ROOT / path
        file.write_text(re.sub(pattern, rf"\g<1>{version}\g<2>", file.read_text(), count=1, flags=re.M))
    for path in LOCK_FILES:
        if (file := ROOT / path).exists():
            file.write_text(re.sub(LOCKED_SDK, rf"\g<1>{version}\g<2>", file.read_text(), count=1, flags=re.M))


def prepare(version: str) -> None:
    set_version(version)
    changelog = ROOT / "CHANGELOG.md"
    text = changelog.read_text()
    if not re.search(r"^## Unreleased\n\n- ", text, re.M):
        raise SystemExit("CHANGELOG.md has nothing under `## Unreleased`: a release needs at least one entry.")
    dated = f"## Unreleased\n\n## {version} ({datetime.date.today().isoformat()})\n\n- "
    changelog.write_text(re.sub(r"^## Unreleased\n\n- ", dated, text, count=1, flags=re.M))


def publishable(tag: str) -> list[str]:
    errors = []
    if json.loads((ROOT / "typescript/package.json").read_text()).get("private", False):
        errors.append("typescript/package.json has a private package marker. Remove it in an approved release commit.")
    if "Private :: Do Not Upload" in (ROOT / "python/pyproject.toml").read_text():
        errors.append("python/pyproject.toml has a private package marker. Remove it in an approved release commit.")
    errors += [f"{path} is {v}, the tag is {tag}." for path, v in versions().items() if f"v{v}" != tag]
    return errors


def check(base: str) -> list[str]:
    errors: list[str] = []
    found = versions()
    if len(set(found.values())) != 1:
        listed = ", ".join(f"{path} {v}" for path, v in found.items())
        errors.append(f"Both SDKs ship one version, found {listed}. Set the same version in all of them.")

    if changed(base, *SOURCES) and not changed(base, "CHANGELOG.md") and os.environ.get("SKIP_CHANGELOG") != "1":
        errors.append(
            "SDK source changed without a CHANGELOG.md entry. Add a line under `## Unreleased` saying what users"
            " get (or label the PR `no-changelog` if users cannot notice the change)."
        )

    result = plan()
    if result["last_tag"] is None:
        print(f"No release tag yet: the first release will be v{result['current']}. The semver rule starts there.")
    elif result["current"] != result["next"]:
        reasons = "".join(f"\n  - {r}" for r in result["reasons"]) or "\n  - nothing user-facing changed"
        errors.append(
            f"Version is {result['current']} but the changes since {result['last_tag']} make it {result['next']}"
            f" ({result['level']}):{reasons}\n  Set {result['next']} in typescript/package.json,"
            " typescript/src/version.ts and python/pyproject.toml."
        )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check").add_argument("--base", required=True)
    sub.add_parser("plan")
    sub.add_parser("bump")
    sub.add_parser("prepare").add_argument("version")
    sub.add_parser("publishable").add_argument("tag")
    args = parser.parse_args()
    if args.command == "plan":
        print(json.dumps(plan(), indent=2))
        return 0
    if args.command == "bump":
        set_version(str(plan()["next"]))
        print(plan()["next"])
        return 0
    if args.command == "prepare":
        prepare(args.version)
        return 0
    errors = publishable(args.tag) if args.command == "publishable" else check(args.base)
    for error in errors:
        annotation = "::error::" + error.replace("\n", "%0A") if os.environ.get("GITHUB_ACTIONS") else ""
        print(annotation or f"error: {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
