import os

import pytest

# Runs against a local API started with SANDBOXPLEASE_FAKE_PROVIDERS=1; keys come from scripts/e2e-keys.sh.
if not os.environ.get("SANDBOXPLEASE_BASE_URL") or not os.environ.get("SANDBOXPLEASE_TEST_API_KEY"):
    collect_ignore_glob = ["test_*.py"]


@pytest.fixture(autouse=True)
def api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_AGENTS_DISABLE_TRACING", "1")
    monkeypatch.setenv("SANDBOXPLEASE_API_KEY", os.environ.get("SANDBOXPLEASE_TEST_API_KEY", ""))
