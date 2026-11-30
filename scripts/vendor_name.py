"""Fails when a tracked file, a commit message or the pull request names our mobile device vendor.

Mobile devices are presented as our own. The name is kept as a hash so this public repository never spells it.
"""

import hashlib
import os
import subprocess
import sys

NAME_LENGTH = 6
NAME_SHA256 = "8cca37c45e3201646cdba789d3f03a27e59a4bccfdecbe529fbaaf71f518cdf4"


def names_vendor(text: str) -> bool:
    lower = text.lower()
    return any(
        hashlib.sha256(lower[i : i + NAME_LENGTH].encode()).hexdigest() == NAME_SHA256
        for i in range(len(lower) - NAME_LENGTH + 1)
    )


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def leaks(base: str | None = None, pr_text: str = "") -> list[str]:
    found = []
    for path in _git("ls-files", "-z").split("\0"):
        if not path or not os.path.isfile(path):
            continue
        with open(path, "rb") as f:
            data = f.read()
        if b"\0" in data:
            continue
        for number, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            if names_vendor(line):
                found.append(f"{path}:{number}")
    if base:
        for sha in _git("rev-list", f"{base}..HEAD").split():
            if names_vendor(_git("log", "-1", "--format=%B", sha)):
                found.append(f"commit {sha[:8]} message")
    if names_vendor(pr_text):
        found.append("pull request title or body")
    return found


if __name__ == "__main__":
    base = sys.argv[1] if len(sys.argv) > 1 else None
    pr_text = f"{os.environ.get('PR_TITLE', '')}\n{os.environ.get('PR_BODY', '')}"
    found = leaks(base, pr_text)
    if found:
        print("The mobile device vendor is named here; say 'mobile devices' or 'the device service' instead:")
        for where in found:
            print(f"  {where}")
        sys.exit(1)
    print("Nothing names the mobile device vendor.")
