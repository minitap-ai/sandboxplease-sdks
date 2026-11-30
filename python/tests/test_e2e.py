import os

import pytest

from sandboxplease import (
    AsyncSandboxPlease,
    CommandError,
    ExecResult,
    InsufficientCreditsError,
    NoEligibleProviderError,
    SandboxEndedError,
    SandboxPlease,
)

# Runs against a local API with simulated providers; scripts/integration.sh documents the environment.
BASE_URL = os.environ.get("SANDBOXPLEASE_BASE_URL")
pytestmark = pytest.mark.skipif(
    not BASE_URL or os.environ.get("SANDBOXPLEASE_E2E_FAKE") != "1",
    reason="needs a local API with fake providers and SANDBOXPLEASE_E2E_FAKE=1, see scripts/integration.sh",
)


@pytest.fixture
def sp():
    with SandboxPlease(os.environ.get("SANDBOXPLEASE_TEST_API_KEY", ""), base_url=BASE_URL) as client:
        yield client


def test_creates_a_sandbox_streams_exec_output_moves_files_and_kills_it(sp: SandboxPlease):
    sbx = sp.sandboxes.create("e2b/standard", timeout=600)
    assert sbx.provider == "e2b"
    assert sbx.id in [s.id for s in sp.sandboxes.list()]

    chunks: list[str] = []
    assert sbx.exec("echo hi", on_stdout=chunks.append) == ExecResult(stdout="hi\n", stderr="", exit_code=0)
    assert chunks == ["hi\n"]

    sbx.files.write("/app/notes.txt", "héllo")
    assert sbx.files.read("/app/notes.txt") == "héllo"
    assert sbx.files.list("/app") == [{"name": "notes.txt", "path": "/app/notes.txt", "type": "file"}]
    assert sbx.exec("cat /missing").exit_code == 1
    with pytest.raises(CommandError, match="exited with code 1"):
        sbx.exec("cat /missing", check=True)
    assert "3000-" in sbx.ports.url(3000)

    sbx.pause()
    assert sbx.status == "paused"
    sbx.resume()
    assert sbx.status == "running"

    sbx.kill()
    assert sp.sandboxes.get(sbx.id).status == "killed"
    with pytest.raises(SandboxEndedError):
        sbx.exec("echo late")


def test_context_manager_kills_the_sandbox_on_exit(sp: SandboxPlease):
    with sp.sandboxes.create("e2b") as sbx:
        sandbox_id = sbx.id
    assert sp.sandboxes.get(sandbox_id).status == "killed"


def test_falls_back_past_a_provider_lacking_a_required_feature_or_reports_why_none_fits(sp: SandboxPlease):
    with sp.sandboxes.create(provider={"order": ["modal"], "require": ["ports"]}) as sbx:
        assert sbx.provider != "modal"

    with pytest.raises(NoEligibleProviderError) as exc:
        sp.sandboxes.create(provider={"only": ["modal"], "require": ["ports"], "allow_fallbacks": False})
    assert exc.value.skipped == [{"provider": "modal", "reason": "does not support ports"}]


def test_routes_on_capability_values_and_minimums_naming_the_one_a_provider_misses(sp: SandboxPlease):
    with sp.sandboxes.create(provider={"require": {"pause": True, "isolation": "microvm"}}) as sbx:
        facts = next(p for p in sp.catalog()["providers"] if p["id"] == sbx.provider)["capabilities"]
        assert (facts["pause"].get("value"), facts["isolation"].get("value")) == (True, "microvm")

    with pytest.raises(NoEligibleProviderError) as exc:
        sp.sandboxes.create(provider={"only": ["e2b"], "require": {"vcpu": 1000}, "allow_fallbacks": False})
    assert exc.value.skipped == [{"provider": "e2b", "reason": "does not support vcpu>=1000"}]


def test_attaches_gpus_on_a_provider_offering_them_and_prices_them_in(sp: SandboxPlease):
    provider, offer = next(
        (p, g)
        for p in sp.catalog()["providers"]
        if not p.get("byok_only")
        for g in p.get("gpus", [])
        if g["type"] == "T4"
    )
    with sp.sandboxes.create(gpu={"type": "T4", "count": 2}, provider={"only": [provider["id"]]}) as sbx:
        assert sbx.gpu == {"type": "T4", "count": 2, "vram_gb": offer["vram_gb"]}
        size = next(s["price_per_hour"] for s in provider["sizes"] if s["name"] == "standard")
        assert size is not None
        bundled = offer.get("bundled")
        per_gpu = offer["price_per_gpu_hour"] + (bundled["price_per_hour"] if bundled else 0)
        assert sbx.price_per_hour == pytest.approx((0 if bundled else size) + 2 * per_gpu)


def test_snapshots_a_sandbox_and_starts_copies_of_it_on_the_same_provider(sp: SandboxPlease):
    sbx = sp.sandboxes.create("e2b")
    sbx.files.write("/app/marker.txt", "before the snapshot")
    snap = sbx.snapshot()
    assert (snap["sandbox_id"], snap["provider"], snap["status"]) == (sbx.id, "e2b", "ready")

    copies = sp.sandboxes.create(from_snapshot=snap["id"], count=2)
    assert [(c.provider, c.from_snapshot) for c in copies] == [("e2b", snap["id"])] * 2
    assert [c.files.read("/app/marker.txt") for c in copies] == ["before the snapshot"] * 2

    for s in [sbx, *copies]:
        s.kill()
    assert sp.snapshots.delete(snap["id"])["status"] == "deleted"
    assert snap["id"] not in [s["id"] for s in sp.snapshots.list()]


def test_raises_insufficient_credits_when_the_account_has_no_credits():
    with SandboxPlease(os.environ.get("SANDBOXPLEASE_TEST_BROKE_API_KEY", ""), base_url=BASE_URL) as broke:
        with pytest.raises(InsufficientCreditsError) as exc:
            broke.sandboxes.create("e2b")
    assert exc.value.balance == 0


@pytest.mark.anyio
async def test_async_client_streams_exec_and_kills_on_exit():
    async with AsyncSandboxPlease(os.environ.get("SANDBOXPLEASE_TEST_API_KEY", ""), base_url=BASE_URL) as sp:
        assert "e2b" in [p["id"] for p in (await sp.catalog())["providers"]]
        async with await sp.sandboxes.create("e2b") as sbx:
            chunks: list[str] = []
            result = await sbx.exec("echo hi", on_stdout=chunks.append)
            assert (result.exit_code, chunks) == (0, ["hi\n"])
            await sbx.files.write("/a.txt", "x")
            assert await sbx.files.read("/a.txt") == "x"
        assert (await sp.sandboxes.get(sbx.id)).status == "killed"


@pytest.fixture
def anyio_backend():
    return "asyncio"
