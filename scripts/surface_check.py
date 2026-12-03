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


def class_body(source: str, lang: str, name: str) -> str:
    """The text of class `name`, up to the next top-level class; empty when the class does not exist."""
    start = re.search(rf"^(export )?class {re.escape(name)}\b", source, re.M)
    if not start:
        return ""
    end = re.compile(r"^(export )?class \w" if lang == "ts" else r"^class \w", re.M).search(source, start.end())
    return source[start.end() : end.start() if end else len(source)]


def has_route(source: str, lang: str, claim: str) -> bool:
    if re.search(patterns("routes", claim)[lang], source):
        return True
    # `builds.create` is the method `create` of the class behind `sandbox.builds` (Builds, AsyncBuilds in Python).
    namespace, _, method = claim.rpartition(".")
    if not namespace or "." in namespace:
        return False
    cls = namespace[0].upper() + namespace[1:]
    method_pattern = patterns("routes", method)[lang]
    return any(re.search(method_pattern, class_body(source, lang, c)) for c in (cls, f"Async{cls}"))


def missing(
    manifest: dict, ts: str, py: str, kinds: tuple[str, ...] = ("request_fields", "routes", "response_fields", "prices")
) -> list[str]:
    sources = {"ts": ts, "py": py}
    problems = []
    for kind in kinds:
        for name, surfaces in manifest.get(kind, {}).items():
            for lang in ("ts", "py"):
                claim = surfaces[lang]
                if not isinstance(claim, str):
                    continue
                found = (
                    has_route(sources[lang], lang, claim)
                    if kind == "routes"
                    else re.search(patterns(kind, claim)[lang], sources[lang])
                )
                if not found:
                    problems.append(f"{kind} {name}: {lang} has no `{claim}`")
    return problems


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--advisory"]
    advisory = "--advisory" in sys.argv[1:]
    manifest = json.loads(Path(args[0]).read_text())
    sdk = Path(args[1]) if len(args) > 1 else ROOT
    ts = source(sdk / "typescript" / "src", ".ts")
    py = source(sdk / "python" / "src" / "sandboxplease", ".py")
    # Response fields come from the generated wire types, which the API sync pull request updates: with --advisory
    # (the API's main is allowed to run ahead of that pull request) they only warn. Hand-written surfaces always fail.
    strict_kinds = (
        ("request_fields", "routes", "prices")
        if advisory
        else ("request_fields", "routes", "response_fields", "prices")
    )
    problems = missing(manifest, ts, py, strict_kinds)
    if advisory:
        for problem in missing(manifest, ts, py, ("response_fields",)):
            print(f"::warning::{problem} (the API sync pull request adds it)", file=sys.stderr)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print("Add them to both SDKs, or ask the API maintainers to mark them not applicable.", file=sys.stderr)
        return 1
    print(f"SDKs cover every surface the API declares ({sum(len(manifest[k]) for k in manifest)} entries).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
