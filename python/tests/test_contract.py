import os

import pytest

from sandboxplease import (
    AsyncSandboxPlease,
    AuthenticationError,
    CommandError,
    ExecResult,
    NotFoundError,
    SandboxEndedError,
    SandboxPlease,
)

# Provider-agnostic: runs against any SandboxPlease API (with simulated or real providers).
BASE_URL = os.environ.get("SANDBOXPLEASE_BASE_URL")
API_KEY = os.environ.get("SANDBOXPLEASE_TEST_API_KEY")
pytestmark = pytest.mark.skipif(
    not BASE_URL or not API_KEY, reason="SANDBOXPLEASE_BASE_URL and SANDBOXPLEASE_TEST_API_KEY are not set"
)


def test_sync_client_creates_runs_moves_a_file_and_kills():
    with SandboxPlease(API_KEY, base_url=BASE_URL) as sp:
        sbx = sp.sandboxes.create(timeout=300)
        try:
            assert sbx.status == "running"
            assert sbx.price_per_hour >= 0
            assert sbx.exec("echo contract") == ExecResult(stdout="contract\n", stderr="", exit_code=0)
            with pytest.raises(CommandError):
                sbx.exec("exit 3", check=True)
            sbx.files.write("/tmp/sp-contract.txt", "héllo")
            assert sbx.files.read("/tmp/sp-contract.txt") == "héllo"
        finally:
            sbx.kill()
        assert sp.sandboxes.get(sbx.id).status == "killed"
        with pytest.raises(SandboxEndedError):
            sbx.exec("echo late")


@pytest.mark.anyio
async def test_async_client_creates_runs_and_kills_on_exit():
    async with AsyncSandboxPlease(API_KEY, base_url=BASE_URL) as sp:
        async with await sp.sandboxes.create(timeout=300) as sbx:
            assert (await sbx.exec("echo contract")).stdout == "contract\n"
            await sbx.files.write("/tmp/sp-contract.txt", "x")
            assert await sbx.files.read("/tmp/sp-contract.txt") == "x"
        assert (await sp.sandboxes.get(sbx.id)).status == "killed"


def test_api_errors_map_to_typed_errors():
    with SandboxPlease("sp-v1-not-a-real-key", base_url=BASE_URL, max_retries=0) as stranger:
        with pytest.raises(AuthenticationError):
            stranger.sandboxes.list()
    with SandboxPlease(API_KEY, base_url=BASE_URL) as sp:
        with pytest.raises(NotFoundError):
            sp.sandboxes.get("sbx_does_not_exist")


@pytest.fixture
def anyio_backend():
    return "asyncio"
