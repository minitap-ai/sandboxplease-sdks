"""Fails when the SDKs lack a field or route the API's surface manifest says they have.

Usage: python3 scripts/surface_check.py <surface-matrix.json> [sdk-checkout]
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def source(directory: Path, suffix: str) -> str:
    return "\n".join(p.read_text() for p in sorted(directory.rglob(f"*{suffix}")))


def patterns(kind: str, name: str) -> dict[str, str]:
    n = re.escape(name)
    if kind == "routes":
        return {"ts": rf"\b{n}\s*\(", "py": rf"\bdef {n}\("}
    if kind == "response_fields":
        return {"ts": rf"\b{n}\??:", "py": rf"\bdef {n}\(|\bself\.{n}\b"}
    if kind == "prices":
        return {"ts": rf"\b{n}\??:|\b(type|interface) {n}\b", "py": rf"\b{n}\s*:|\bclass {n}\b"}
    return {"ts": rf"\b{n}\??:", "py": rf"\b{n}\s*:"}


def missing(manifest: dict, ts: str, py: str) -> list[str]:
    sources = {"ts": ts, "py": py}
    problems = []
    for kind in ("request_fields", "routes", "response_fields", "prices"):
        for name, surfaces in manifest.get(kind, {}).items():
            for lang in ("ts", "py"):
                claim = surfaces[lang]
                if isinstance(claim, str) and not re.search(patterns(kind, claim)[lang], sources[lang]):
                    problems.append(f"{kind} {name}: {lang} has no `{claim}`")
    return problems


def main() -> int:
    manifest = json.loads(Path(sys.argv[1]).read_text())
    sdk = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT
    problems = missing(
        manifest,
        source(sdk / "typescript" / "src", ".ts"),
        source(sdk / "python" / "src" / "sandboxplease", ".py"),
    )
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print("Add them to both SDKs, or ask the API maintainers to mark them not applicable.", file=sys.stderr)
        return 1
    print(f"SDKs cover every surface the API declares ({sum(len(manifest[k]) for k in manifest)} entries).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
