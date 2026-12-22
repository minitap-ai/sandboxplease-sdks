import hashlib
import subprocess

import pytest
import vendor_name


@pytest.fixture
def vendor(monkeypatch):
    monkeypatch.setattr(vendor_name, "NAME_SHA256", hashlib.sha256(b"acmebo").hexdigest())


def git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True
    )


def test_finds_the_name_in_any_case_inside_a_longer_word(vendor):
    assert vendor_name.names_vendor("new AcmeBoClient(key)")
    assert not vendor_name.names_vendor("Mobile devices run on Minitap Machines")


def test_reports_files_commit_messages_and_the_pull_request(vendor, tmp_path, monkeypatch):
    (tmp_path / "README.md").write_text("# SDK\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "init")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True).stdout.strip()
    (tmp_path / "examples").mkdir()
    (tmp_path / "examples" / "phone.ts").write_text("ok\n// via ACMEBO\n")
    (tmp_path / "logo.png").write_bytes(b"\0acmebo")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "feat: phones on acmebo")
    monkeypatch.chdir(tmp_path)

    found = vendor_name.leaks(base, "Devices\nBacked by Acmebo")

    assert found[0] == "examples/phone.ts:2"
    assert found[1].endswith("message")
    assert found[2:] == ["pull request title or body"]
    assert vendor_name.leaks(None, "Devices") == ["examples/phone.ts:2"]
