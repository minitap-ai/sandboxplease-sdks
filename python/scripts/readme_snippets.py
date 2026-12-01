"""Typechecks every Python code block of the READMEs with pyright, adding the import and client a snippet assumes."""

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
READMES = [ROOT / "README.md", ROOT / "python" / "README.md"]
BLOCK = re.compile(r"^```python\n(.*?)^```$", re.M | re.S)


def snippets() -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for readme in READMES:
        for code in BLOCK.findall(readme.read_text()):
            prelude: list[str] = []
            if not re.search(r"^from sandboxplease import .*\bSandboxPlease\b", code, re.M):
                prelude.append("from sandboxplease import SandboxPlease")
            if not re.search(r"^sp = |\bas sp\b", code, re.M):
                prelude.append("sp = SandboxPlease()")
            found.append((str(readme.relative_to(ROOT)), "\n".join([*prelude, code])))
    return found


def main() -> int:
    blocks = snippets()
    with tempfile.TemporaryDirectory() as tmp:
        for n, (readme, code) in enumerate(blocks, 1):
            Path(tmp, f"snippet_{n}.py").write_text(f"# {readme}\n{code}")
        Path(tmp, "pyrightconfig.json").write_text(json.dumps({"typeCheckingMode": "standard"}))
        result = subprocess.run(["pyright", "--pythonpath", sys.executable, "-p", tmp, tmp])
    print(f"{len(blocks)} README snippets")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
