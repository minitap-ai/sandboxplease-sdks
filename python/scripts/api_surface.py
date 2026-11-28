"""Print the public API of the sandboxplease package, one line per symbol, for etc/sandboxplease.api.txt.

Usage: uv run python scripts/api_surface.py [--check]
"""

import sys
from pathlib import Path

import griffe

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "etc" / "sandboxplease.api.txt"
DUNDERS = {"__init__", "__enter__", "__exit__", "__aenter__", "__aexit__", "__iter__", "__aiter__"}
STARS = {griffe.ParameterKind.var_positional: "*", griffe.ParameterKind.var_keyword: "**"}


def is_public(name: str) -> bool:
    return not name.startswith("_") or name in DUNDERS


def parameters(fn: griffe.Function) -> str:
    out: list[str] = []
    for p in fn.parameters:
        star = STARS.get(p.kind, "") if p.kind else ""
        text = star + p.name
        if p.annotation is not None:
            text += f": {p.annotation}"
        if p.default is not None and not star:
            text += f" = {p.default}"
        if p.kind is griffe.ParameterKind.keyword_only and not any(o.startswith("*") for o in out):
            out.append("*")
        out.append(text)
    return ", ".join(out)


def render(obj: griffe.Object | griffe.Alias, prefix: str) -> list[str]:
    path = f"{prefix}{obj.name}"
    if isinstance(obj, griffe.Function):
        if "property" in obj.labels:
            return [f"property {path}: {obj.returns}"]
        kind = "async def" if "async" in obj.labels else "def"
        return [f"{kind} {path}({parameters(obj)}) -> {obj.returns}"]
    if isinstance(obj, griffe.Attribute):
        if obj.annotation is None:
            return [f"{path} = {obj.value}" if prefix == "" else path]
        return [f"{path}: {obj.annotation}"]
    if isinstance(obj, griffe.Class):
        lines = [f"class {path}({', '.join(str(b) for b in obj.bases)})"]
        for name, member in sorted(obj.members.items()):
            if is_public(name):
                lines += render(member, f"{path}.")
        return lines
    return []


def surface() -> str:
    package = griffe.load("sandboxplease", search_paths=[str(ROOT / "src")])
    assert isinstance(package, griffe.Module)
    lines = [f"__all__ = {sorted(str(name) for name in package.exports or [])}"]
    for module in sorted(package.modules.values(), key=lambda m: m.name):
        for name, member in sorted(module.members.items()):
            if is_public(name) and isinstance(member, griffe.Class | griffe.Attribute):
                lines += render(member, "")
    return "\n".join(lines) + "\n"


def main() -> int:
    current = surface()
    if "--check" in sys.argv:
        if REPORT.read_text() == current:
            return 0
        print(
            f"{REPORT.relative_to(ROOT)} is out of date: the public API changed.\n"
            "Run `uv run python scripts/api_surface.py` and commit it with the version bump and CHANGELOG entry.",
            file=sys.stderr,
        )
        return 1
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(current)
    return 0


if __name__ == "__main__":
    sys.exit(main())
