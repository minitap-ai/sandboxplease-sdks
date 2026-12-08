import json
import traceback
from importlib.metadata import version
from typing import Any

import httpx
import pytest

from sandboxplease import (
    AsyncSandboxPlease,
    AuthenticationError,
    CommandError,
    DeviceLimitError,
    ExecResult,
    FeatureNotLiveError,
    InsufficientCreditsError,
    InvalidRequestError,
    KeyLimitError,
    KeyPolicyError,
    NoEligibleProviderError,
    NotFoundError,
    PermissionDeniedError,
    ProviderError,
    RateLimitError,
    SandboxEndedError,
    SandboxPausedError,
    SandboxPlease,
    UpgradeRequiredError,
)
from sandboxplease._errors import SandboxPleaseError, error_from_response, error_from_stream_event
from sandboxplease._shared import ExecCollector, backoff_delay


def test_maps_api_error_codes_to_typed_errors_carrying_their_details():
    no_provider = error_from_response(
        400,
        {
            "error": {
                "code": "no_eligible_provider",
                "message": "No provider matches this request",
                "details": {"skipped": [{"provider": "e2b", "reason": "ignored"}]},
            }
        },
    )
    assert isinstance(no_provider, NoEligibleProviderError)
    assert no_provider.skipped == [{"provider": "e2b", "reason": "ignored"}]

    broke = error_from_response(
        402, {"error": {"code": "insufficient_credits", "message": "x", "details": {"balance": 0.2}}}
    )
    assert isinstance(broke, InsufficientCreditsError)
    assert broke.balance == 0.2

    free = error_from_response(
        402,
        {
            "error": {
                "code": "upgrade_required",
                "message": "The free try runs the smallest size only",
                "upgrade_url": "https://sandboxplease.com/settings/credits",
                "free_seconds_left": 240,
                "details": {"balance": 0, "asked": "large"},
            }
        },
    )
    assert isinstance(free, UpgradeRequiredError)
    assert isinstance(free, InsufficientCreditsError)
    assert (free.upgrade_url, free.free_seconds_left, free.asked, free.balance) == (
        "https://sandboxplease.com/settings/credits",
        240,
        "large",
        0,
    )

    devices = error_from_response(
        429,
        {
            "error": {
                "code": "device_limit_reached",
                "message": "x",
                "details": {"limit": 10, "in_use": 9, "requested": 3},
            }
        },
    )
    assert isinstance(devices, DeviceLimitError)
    assert isinstance(devices, RateLimitError)
    assert (devices.limit, devices.in_use, devices.requested) == (10, 9, 3)


def test_names_the_key_policy_rule_that_refused_the_call():
    refused = error_from_response(
        403, {"error": {"code": "policy_violation", "message": "x", "details": {"rule": "allowed_regions"}}}
    )
    assert isinstance(refused, KeyPolicyError)
    assert refused.rule == "allowed_regions"
    assert isinstance(error_from_response(403, {"error": {"code": "key_disabled", "message": "x"}}), KeyPolicyError)

    capped = error_from_response(
        429, {"error": {"code": "policy_limit_reached", "message": "x", "details": {"rule": "max_running"}}}
    )
    assert isinstance(capped, RateLimitError)
    assert capped.rule == "max_running"


def test_tells_a_key_limit_a_paused_sandbox_and_an_account_limit_apart():
    capped = error_from_response(
        402, {"error": {"code": "key_limit_reached", "message": "x", "details": {"rule": "daily_cap_usd"}}}
    )
    assert isinstance(capped, KeyLimitError)
    assert isinstance(capped, InsufficientCreditsError)
    assert capped.rule == "daily_cap_usd"
    assert isinstance(
        error_from_response(409, {"error": {"code": "sandbox_paused", "message": "x"}}), SandboxPausedError
    )
    young = error_from_response(403, {"error": {"code": "new_account_limit", "message": "x"}})
    assert isinstance(young, PermissionDeniedError)
    assert young.code == "new_account_limit"


def test_falls_back_to_the_http_status_when_the_body_is_not_an_api_error():
    err = error_from_response(401, None)
    assert isinstance(err, AuthenticationError)
    assert (err.status, err.code, err.message) == (401, "http_error", "HTTP 401")
    assert type(error_from_response(500, "oops")) is SandboxPleaseError


def test_exec_collector_streams_output_and_raises_on_error_events():
    seen: list[str] = []
    collector = ExecCollector(seen.append, None)
    for event in [
        {"type": "stdout", "data": "héllo"},
        {"type": "stderr", "data": "warn"},
        {"type": "exit", "exit_code": 3},
    ]:
        collector.feed(json.dumps(event))
    collector.feed("")
    assert seen == ["héllo"]
    assert collector.result("x", check=False) == ExecResult(stdout="héllo", stderr="warn", exit_code=3)
    with pytest.raises(CommandError) as failed:
        collector.result("x", check=True)
    assert str(failed.value) == "[command_failed] `x` exited with code 3\n  hint: stderr:\n    warn"

    with pytest.raises(ProviderError, match="sandbox crashed"):
        collector.feed(json.dumps({"type": "error", "message": "sandbox crashed"}))


def test_error_message_carries_the_hint_docs_link_and_request_id_from_the_header():
    body = {
        "error": {"code": "invalid_key", "message": "Key revoked", "hint": "Create a new key", "docs_url": "https://d"}
    }
    err = error_from_response(401, body, "req_header")
    assert (err.hint, err.docs_url, err.request_id) == ("Create a new key", "https://d", "req_header")
    assert str(err) == "[invalid_key] Key revoked\n  hint: Create a new key\n  docs: https://d\n  request: req_header"


def _no_sleep(_: float) -> None:
    pass


def _client(handler: httpx.MockTransport, monkeypatch: pytest.MonkeyPatch, max_retries: int = 2) -> SandboxPlease:
    monkeypatch.setattr("sandboxplease._client.time.sleep", _no_sleep)
    sp = SandboxPlease("sp-test", base_url="http://api.test", max_retries=max_retries)
    sp._client._transport = handler  # pyright: ignore[reportPrivateUsage]
    return sp


def test_create_retries_on_503_with_the_same_idempotency_key(monkeypatch: pytest.MonkeyPatch):
    keys: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        keys.append(request.headers["idempotency-key"])
        if len(keys) == 1:
            return httpx.Response(503)
        return httpx.Response(201, json={"id": "sbx_1", "provider": "e2b", "status": "running"})

    sbx = _client(httpx.MockTransport(handle), monkeypatch).sandboxes.create()
    assert sbx.id == "sbx_1"
    assert len(keys) == 2 and keys[0] == keys[1]


def test_fallback_says_which_provider_the_router_left_and_why(monkeypatch: pytest.MonkeyPatch):
    bodies = [
        {"id": "sbx_1", "provider": "upstash", "fallback": {"from": "e2b", "reason": "plan_limit"}},
        {"id": "sbx_2", "provider": "e2b", "fallback": None},
        {"id": "sbx_3", "provider": "e2b", "fallback": True},
    ]
    transport = httpx.MockTransport(lambda _: httpx.Response(201, json=bodies.pop(0)))
    sp = _client(transport, monkeypatch)
    assert sp.sandboxes.create(provider={"order": ["e2b", "upstash"]}).fallback == {
        "from": "e2b",
        "reason": "plan_limit",
    }
    assert sp.sandboxes.create().fallback is None
    assert sp.sandboxes.create().fallback is None


def test_gives_up_after_max_retries_and_does_not_retry_unsafe_requests(monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        if request.url.path == "/v1/sandboxes/sbx_1":
            return httpx.Response(200, json={"id": "sbx_1", "provider": "e2b", "status": "running"})
        return httpx.Response(429, json={"error": {"code": "too_many_sandboxes", "message": "20 running"}})

    sp = _client(httpx.MockTransport(handle), monkeypatch, max_retries=1)
    with pytest.raises(RateLimitError):
        sp.sandboxes.list()
    assert calls == ["GET", "GET"]

    calls.clear()
    with pytest.raises(RateLimitError):
        sp.sandboxes.get("sbx_1").pause()
    assert calls == ["GET", "POST"]


def test_backoff_is_exponential_with_jitter_and_honours_retry_after():
    for attempt in range(6):
        cap = min(0.5 * 2**attempt, 8.0)
        assert cap / 2 <= backoff_delay(attempt, None) <= cap
    assert backoff_delay(0, "3") == 3.0
    assert backoff_delay(0, "600") == 30.0


def test_reads_the_key_and_base_url_from_the_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SANDBOXPLEASE_API_KEY", "sp-from-env")
    monkeypatch.setenv("SANDBOXPLEASE_BASE_URL", "http://env.test/")
    sp = SandboxPlease()
    assert str(sp._client.base_url) == "http://env.test"  # pyright: ignore[reportPrivateUsage]
    assert sp._client.headers["authorization"] == "Bearer sp-from-env"  # pyright: ignore[reportPrivateUsage]
    assert sp._client.headers["user-agent"] == f"sandboxplease-python/{version('sandboxplease')}"  # pyright: ignore[reportPrivateUsage]

    monkeypatch.delenv("SANDBOXPLEASE_API_KEY")
    with pytest.raises(AuthenticationError, match="export SANDBOXPLEASE_API_KEY"):
        SandboxPlease()


def test_sandbox_exposes_where_it_landed_and_what_it_costs(monkeypatch: pytest.MonkeyPatch):
    info = {
        "id": "sbx_1",
        "provider": "codesandbox",
        "region": "eu",
        "size": {"name": "standard", "cpu": 2, "memory_gb": 4},
        "status": "running",
        "price_per_hour": 0.1488,
        "cold_start_ms": 412,
    }
    sp = _client(httpx.MockTransport(lambda _: httpx.Response(201, json=info)), monkeypatch)
    sbx = sp.sandboxes.create(provider={"region": "eu"})
    assert (sbx.provider, sbx.region, sbx.size["name"], sbx.price_per_hour, sbx.cold_start_ms) == (
        "codesandbox",
        "eu",
        "standard",
        0.1488,
        412,
    )


def test_a_sandbox_that_runs_until_killed_has_no_expiry(monkeypatch: pytest.MonkeyPatch):
    info = {"id": "sbx_1", "provider": "e2b", "expires_at": None}
    sp = _client(httpx.MockTransport(lambda _: httpx.Response(201, json=info)), monkeypatch)
    assert sp.sandboxes.create().expires_at is None


def test_an_uncaught_api_error_ends_at_the_calling_line(monkeypatch: pytest.MonkeyPatch):
    refused = {"error": {"code": "no_eligible_provider", "message": "No provider matches"}}
    sp = _client(httpx.MockTransport(lambda _: httpx.Response(400, json=refused)), monkeypatch)
    with pytest.raises(NoEligibleProviderError) as raised:
        sp.sandboxes.create()
    frames = [f.name for f in traceback.extract_tb(raised.value.__traceback__)]
    assert frames == ["test_an_uncaught_api_error_ends_at_the_calling_line", "wrapper"]


def test_sends_provider_and_exec_options_verbatim_and_exposes_the_native_sandbox(monkeypatch: pytest.MonkeyPatch):
    bodies: list[dict[str, object]] = []
    info = {
        "id": "sbx_1",
        "provider": "e2b",
        "status": "running",
        "provider_sandbox_id": "i9xk3l2q8m1n0p7r6s5t",
        "provider_metadata": {"sandboxID": "i9xk3l2q8m1n0p7r6s5t", "domain": "e2b.app"},
    }

    def handle(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        if request.url.path.endswith("/exec"):
            return httpx.Response(200, text='{"type":"exit","exit_code":0}\n')
        return httpx.Response(201, json=info)

    sbx = _client(httpx.MockTransport(handle), monkeypatch).sandboxes.create(
        "e2b",
        provider_options={"e2b": {"autoPause": True, "envVars": {"API_TOKEN": "x"}}, "modal": {"gpu": "T4"}},
    )
    sbx.exec("apt-get update", exec_options={"vercel": {"sudo": True}})

    assert bodies[0] == {
        "sandbox": "e2b",
        "provider_options": {"e2b": {"autoPause": True, "envVars": {"API_TOKEN": "x"}}, "modal": {"gpu": "T4"}},
    }
    assert bodies[1] == {"cmd": "apt-get update", "exec_options": {"vercel": {"sudo": True}}, "stream": True}
    assert sbx.provider_sandbox_id == "i9xk3l2q8m1n0p7r6s5t"
    assert sbx.provider_metadata == {"sandboxID": "i9xk3l2q8m1n0p7r6s5t", "domain": "e2b.app"}


def test_asks_for_mobile_devices_and_names_the_beta_gate(monkeypatch: pytest.MonkeyPatch):
    bodies: list[dict[str, object]] = []
    phone = {"id": "dev_1", "kind": "android_phone", "os_version": "15"}

    def handle(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        if len(bodies) == 1:
            return httpx.Response(
                201,
                json={"id": "sbx_1", "provider": "minisandbox", "devices": [phone], "device_price_per_minute": 0.05},
            )
        refused = {
            "code": "feature_not_live",
            "message": "x",
            "details": {"feature": "mobile_devices", "coming_soon": ["android_tv"]},
        }
        return httpx.Response(409, json={"error": refused})

    sp = _client(httpx.MockTransport(handle), monkeypatch)
    sbx = sp.sandboxes.create(devices=[{"kind": "android_phone", "os_version": "15"}])
    assert bodies[0] == {"sandbox": "auto", "devices": [{"kind": "android_phone", "os_version": "15"}]}
    assert sbx.devices == [phone]
    assert sbx.device_price_per_minute == 0.05

    with pytest.raises(FeatureNotLiveError) as gated:
        sp.sandboxes.create(devices=[{"kind": "android_tv"}])
    assert gated.value.feature == "mobile_devices"
    assert gated.value.coming_soon == ["android_tv"]


PHONE = {"id": "dev_1", "kind": "android_phone", "os_version": "15"}
PNG = b"\x89PNG\r\n"
BOOTING = {"error": {"code": "device_booting", "message": "The device is still booting"}}


def _device_server(*answers: httpx.Response) -> tuple[httpx.MockTransport, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/sandboxes":
            return httpx.Response(201, json={"id": "sbx_1", "provider": "minisandbox", "devices": [PHONE]})
        requests.append(request)
        return answers[min(len(requests), len(answers)) - 1]

    return httpx.MockTransport(handle), requests


def test_attached_devices_stay_a_list(monkeypatch: pytest.MonkeyPatch):
    transport, _ = _device_server()
    sbx = _client(transport, monkeypatch).sandboxes.create()

    assert isinstance(sbx.devices, list)
    assert sbx.devices == [PHONE]
    assert [d["kind"] for d in sbx.devices] == ["android_phone"]
    assert json.dumps(sbx.devices) == json.dumps([PHONE])


def test_takes_a_device_screenshot_as_image_bytes(monkeypatch: pytest.MonkeyPatch):
    transport, requests = _device_server(httpx.Response(200, content=PNG, headers={"content-type": "image/png"}))
    sbx = _client(transport, monkeypatch).sandboxes.create()

    assert sbx.devices.screenshot("dev_1") == PNG
    assert [(r.method, r.url.path) for r in requests] == [("GET", "/v1/sandboxes/sbx_1/devices/dev_1/screen")]


def test_sends_taps_swipes_text_and_keys_as_one_input_each(monkeypatch: pytest.MonkeyPatch):
    transport, requests = _device_server(httpx.Response(200, json={"ok": True}))
    sbx = _client(transport, monkeypatch).sandboxes.create()

    sbx.devices.tap("dev_1", 540, 1200)
    sbx.devices.swipe("dev_1", 540, 1800, 540, 400)
    sbx.devices.type("dev_1", "hello")
    sbx.devices.key("dev_1", "home")

    assert {(r.method, r.url.path) for r in requests} == {("POST", "/v1/sandboxes/sbx_1/devices/dev_1/input")}
    assert [json.loads(r.content) for r in requests] == [
        {"type": "tap", "x": 540, "y": 1200},
        {"type": "swipe", "x1": 540, "y1": 1800, "x2": 540, "y2": 400},
        {"type": "text", "text": "hello"},
        {"type": "key", "key": "home"},
    ]


def test_waits_for_a_booting_device_then_answers(monkeypatch: pytest.MonkeyPatch):
    booting = httpx.Response(409, json=BOOTING)
    transport, requests = _device_server(booting, booting, httpx.Response(200, content=PNG))
    sbx = _client(transport, monkeypatch).sandboxes.create()

    assert sbx.devices.screenshot("dev_1") == PNG
    assert len(requests) == 3


def test_gives_up_on_a_device_still_booting_after_device_boot_timeout(monkeypatch: pytest.MonkeyPatch):
    slept: list[float] = []
    monkeypatch.setattr("sandboxplease._client.time.sleep", slept.append)
    transport, requests = _device_server(httpx.Response(409, json=BOOTING))
    sp = SandboxPlease("sp-test", base_url="http://api.test", device_boot_timeout=5)
    sp._client._transport = transport  # pyright: ignore[reportPrivateUsage]
    sbx = sp.sandboxes.create()

    with pytest.raises(SandboxPleaseError) as raised:
        sbx.devices.tap("dev_1", 1, 2)

    assert (raised.value.status, raised.value.code) == (409, "device_booting")
    assert sum(slept) == 5
    assert len(requests) == len(slept) + 1


def test_device_calls_do_not_wait_on_other_errors(monkeypatch: pytest.MonkeyPatch):
    transport, requests = _device_server(httpx.Response(404, json={"error": {"code": "not_found", "message": "x"}}))
    sbx = _client(transport, monkeypatch).sandboxes.create()

    with pytest.raises(NotFoundError):
        sbx.devices.key("dev_9", "back")
    assert len(requests) == 1


@pytest.mark.anyio
async def test_async_client_drives_a_device_once_it_has_booted(monkeypatch: pytest.MonkeyPatch):
    async def no_sleep(_: float) -> None:
        pass

    monkeypatch.setattr("sandboxplease._async_client.asyncio.sleep", no_sleep)
    booting = httpx.Response(409, json=BOOTING)
    transport, requests = _device_server(
        booting, httpx.Response(200, content=PNG), httpx.Response(200, json={"ok": True})
    )
    async with AsyncSandboxPlease("sp-test", base_url="http://api.test") as sp:
        sp._client._transport = transport  # pyright: ignore[reportPrivateUsage]
        sbx = await sp.sandboxes.create()
        assert sbx.devices == [PHONE]
        assert await sbx.devices.screenshot("dev_1") == PNG
        await sbx.devices.swipe("dev_1", 1, 2, 3, 4)

    assert [r.url.path.rsplit("/", 1)[1] for r in requests] == ["screen", "screen", "input"]
    assert json.loads(requests[2].content) == {"type": "swipe", "x1": 1, "y1": 2, "x2": 3, "y2": 4}


def test_locks_the_network_down_and_lists_providers_that_cannot(monkeypatch: pytest.MonkeyPatch):
    bodies: list[dict[str, object]] = []
    skipped = [{"provider": "sprites", "reason": "network_policy_unsupported"}]

    def handle(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        if len(bodies) == 1:
            return httpx.Response(201, json={"id": "sbx_1", "provider": "e2b"})
        refused = {"code": "no_eligible_provider", "message": "x", "details": {"skipped": skipped}}
        return httpx.Response(400, json={"error": refused})

    sp = _client(httpx.MockTransport(handle), monkeypatch)
    sp.sandboxes.create(network={"allow": ["pypi.org"]}, provider={"require": ["registries"]})
    assert bodies[0] == {"sandbox": "auto", "network": {"allow": ["pypi.org"]}, "provider": {"require": ["registries"]}}

    with pytest.raises(NoEligibleProviderError) as refused:
        sp.sandboxes.create(network="deny-all", provider={"only": ["sprites"]})
    assert refused.value.skipped == skipped


SNAPSHOT = {"id": "snap_1", "sandbox_id": "sbx_1", "provider": "e2b", "kind": "fork", "status": "ready"}


def test_snapshots_a_sandbox_lists_and_deletes_the_snapshot(monkeypatch: pytest.MonkeyPatch):
    routes: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        routes.append(f"{request.method} {request.url.path}")
        if request.url.path == "/v1/sandboxes":
            return httpx.Response(201, json={"id": "sbx_1", "provider": "e2b"})
        if request.method == "GET":
            return httpx.Response(200, json={"data": [SNAPSHOT]})
        if request.method == "DELETE":
            return httpx.Response(200, json={**SNAPSHOT, "status": "deleted"})
        return httpx.Response(201, json=SNAPSHOT)

    sp = _client(httpx.MockTransport(handle), monkeypatch)
    snap = sp.sandboxes.create().snapshot()
    assert snap == SNAPSHOT
    assert sp.snapshots.list() == [SNAPSHOT]
    assert sp.snapshots.delete(snap["id"])["status"] == "deleted"
    assert routes[1:] == ["POST /v1/sandboxes/sbx_1/snapshot", "GET /v1/snapshots", "DELETE /v1/snapshots/snap_1"]


def test_starts_count_sandboxes_from_a_snapshot_and_returns_them_all(monkeypatch: pytest.MonkeyPatch):
    bodies: list[dict[str, object]] = []
    copies = [{"id": f"sbx_{n}", "provider": "e2b", "from_snapshot": "snap_1"} for n in (1, 2)]

    def handle(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(201, json={"data": copies})

    sandboxes = _client(httpx.MockTransport(handle), monkeypatch).sandboxes.create(from_snapshot="snap_1", count=2)
    assert bodies == [{"sandbox": "auto", "from_snapshot": "snap_1", "count": 2}]
    assert [(s.id, s.from_snapshot) for s in sandboxes] == [("sbx_1", "snap_1"), ("sbx_2", "snap_1")]


@pytest.mark.anyio
async def test_async_client_starts_count_sandboxes_from_a_snapshot():
    copies = [{"id": f"sbx_{n}", "provider": "e2b", "from_snapshot": "snap_1"} for n in (1, 2)]
    async with AsyncSandboxPlease("sp-test", base_url="http://api.test") as sp:
        sp._client._transport = httpx.MockTransport(  # pyright: ignore[reportPrivateUsage]
            lambda _: httpx.Response(201, json={"data": copies})
        )
        sandboxes = await sp.sandboxes.create(from_snapshot="snap_1", count=2)
    assert [s.id for s in sandboxes] == ["sbx_1", "sbx_2"]


LIVE_VIEW = {
    "url": "https://sandboxplease.com/live/sbx_1#t=abc",
    "kind": "browser",
    "view_only": True,
    "expires_at": "2026-12-03T13:00:00.000Z",
}


def test_asks_for_a_live_view_link_and_returns_it(monkeypatch: pytest.MonkeyPatch):
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/v1/sandboxes":
            return httpx.Response(201, json={"id": "sbx_1", "provider": "e2b"})
        return httpx.Response(200, json=LIVE_VIEW)

    sbx = _client(httpx.MockTransport(handle), monkeypatch).sandboxes.create()
    assert sbx.live_view(kind="browser", view_only=True) == LIVE_VIEW
    assert sbx.live_view()
    assert [f"{r.method} {r.url.path}" for r in requests[1:]] == ["POST /v1/sandboxes/sbx_1/live-view"] * 2
    assert [json.loads(r.content) for r in requests[1:]] == [
        {"kind": "browser", "view_only": True},
        {"kind": "desktop", "view_only": False},
    ]


DEVICE_LIVE_VIEW = {**LIVE_VIEW, "kind": "device"}


def test_asks_for_a_device_live_view_with_its_id(monkeypatch: pytest.MonkeyPatch):
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/v1/sandboxes":
            return httpx.Response(201, json={"id": "sbx_1", "provider": "minisandbox"})
        return httpx.Response(200, json=DEVICE_LIVE_VIEW)

    sbx = _client(httpx.MockTransport(handle), monkeypatch).sandboxes.create()
    assert sbx.live_view(kind="device", device_id="dev_1", view_only=True) == DEVICE_LIVE_VIEW
    assert sbx.live_view(device_id="dev_1")["kind"] == "device"
    assert [json.loads(r.content) for r in requests[1:]] == [
        {"kind": "device", "view_only": True, "device_id": "dev_1"},
        {"kind": "device", "view_only": False, "device_id": "dev_1"},
    ]


def test_refuses_a_device_live_view_without_a_device_id_before_any_request(monkeypatch: pytest.MonkeyPatch):
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(201, json={"id": "sbx_1", "provider": "minisandbox"})

    sbx = _client(httpx.MockTransport(handle), monkeypatch).sandboxes.create()
    with pytest.raises(InvalidRequestError) as raised:
        sbx.live_view(kind="device")
    assert (raised.value.status, raised.value.code) == (0, "invalid_request")
    with pytest.raises(InvalidRequestError):
        sbx.live_view(kind="browser", device_id="dev_1")
    assert len(requests) == 1


def test_a_sandbox_without_a_desktop_refuses_a_live_view_with_the_api_hint(monkeypatch: pytest.MonkeyPatch):
    error = {"code": "unsupported", "message": "e2b has no live view", "hint": "Create the sandbox with ..."}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/sandboxes":
            return httpx.Response(201, json={"id": "sbx_1", "provider": "e2b"})
        return httpx.Response(400, json={"error": error})

    sbx = _client(httpx.MockTransport(handle), monkeypatch).sandboxes.create()
    with pytest.raises(SandboxPleaseError) as raised:
        sbx.live_view()
    assert (raised.value.status, raised.value.code, raised.value.hint) == (400, "unsupported", error["hint"])


@pytest.mark.anyio
async def test_async_client_asks_for_a_live_view_link():
    paths: list[str] = []
    bodies: list[bytes] = []

    def handle(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        bodies.append(request.content)
        if request.url.path == "/v1/sandboxes":
            return httpx.Response(201, json={"id": "sbx_1", "provider": "e2b"})
        return httpx.Response(200, json=LIVE_VIEW)

    async with AsyncSandboxPlease("sp-test", base_url="http://api.test") as sp:
        sp._client._transport = httpx.MockTransport(handle)  # pyright: ignore[reportPrivateUsage]
        sbx = await sp.sandboxes.create()
        assert await sbx.live_view(kind="browser", view_only=True) == LIVE_VIEW
        await sbx.live_view(device_id="dev_1")
    assert paths == ["/v1/sandboxes", "/v1/sandboxes/sbx_1/live-view", "/v1/sandboxes/sbx_1/live-view"]
    assert json.loads(bodies[-1]) == {"kind": "device", "view_only": False, "device_id": "dev_1"}


def test_an_expired_snapshot_raises_not_found(monkeypatch: pytest.MonkeyPatch):
    expired = {"error": {"code": "snapshot_expired", "message": "Snapshot snap_1 expired"}}
    sp = _client(httpx.MockTransport(lambda _: httpx.Response(410, json=expired)), monkeypatch)
    with pytest.raises(NotFoundError) as raised:
        sp.sandboxes.create(from_snapshot="snap_1")
    assert (raised.value.status, raised.value.code) == (410, "snapshot_expired")


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_kills_every_sandbox_in_reach_in_one_call_and_sends_only_the_filters_given(monkeypatch: pytest.MonkeyPatch):
    requests: list[httpx.Request] = []
    result = {"killed": 1, "pending": 0, "killed_ids": ["sbx_1"], "pending_ids": []}

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=result)

    sp = _client(httpx.MockTransport(handle), monkeypatch)
    assert sp.sandboxes.kill_all(provider="e2b") == result
    assert sp.sandboxes.kill_all()["killed"] == 1
    assert [(r.method, r.url.path, json.loads(r.content)) for r in requests] == [
        ("POST", "/v1/sandboxes/kill-all", {"provider": "e2b"}),
        ("POST", "/v1/sandboxes/kill-all", {}),
    ]


def test_quotes_the_create_arguments_without_starting_anything(monkeypatch: pytest.MonkeyPatch):
    requests: list[httpx.Request] = []
    quote = {"view": "public", "candidates": [{"provider": "instabox"}], "skipped": []}

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=quote)

    sp = _client(httpx.MockTransport(handle), monkeypatch)
    assert sp.quote(gpu={"type": "A100"}, duration=3600) == quote
    assert [(r.method, r.url.path, json.loads(r.content)) for r in requests] == [
        ("POST", "/v1/quote", {"sandbox": "auto", "gpu": {"type": "A100"}, "duration": 3600}),
    ]


def test_sends_idle_timeout_and_older_than_hours_and_reads_the_key(monkeypatch: pytest.MonkeyPatch):
    requests: list[tuple[str, dict[str, object] | None]] = []
    key = {"name": "ci", "balance_usd": 24.5, "credit_limit_usd": None, "limit_remaining_usd": None}

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(
            (f"{request.method} {request.url.path}", json.loads(request.content) if request.content else None)
        )
        if request.url.path == "/v1/key":
            return httpx.Response(200, json=key)
        if request.url.path == "/v1/sandboxes/kill-all":
            return httpx.Response(200, json={"killed": 0, "pending": 0, "killed_ids": [], "pending_ids": []})
        return httpx.Response(201, json={"id": "sbx_1", "provider": "e2b", "idle_timeout": 300})

    sp = _client(httpx.MockTransport(handle), monkeypatch)
    assert sp.sandboxes.create(idle_timeout=300).idle_timeout == 300
    sp.sandboxes.kill_all(older_than_hours=6)
    assert sp.key() == key
    assert requests == [
        ("POST /v1/sandboxes", {"sandbox": "auto", "idle_timeout": 300}),
        ("POST /v1/sandboxes/kill-all", {"older_than_hours": 6}),
        ("GET /v1/key", None),
    ]


TEMPLATES = {
    "data": [
        {"name": "my-app", "provider": "e2b", "source": "yours", "size": None, "tools": [], "usable_on": ["byok"]}
    ],
    "providers": [{"id": "e2b", "any_image": False, "yours": "listed"}],
}


def test_lists_templates_for_one_provider_when_asked(monkeypatch: pytest.MonkeyPatch):
    urls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        urls.append(str(request.url))
        return httpx.Response(200, json=TEMPLATES)

    sp = _client(httpx.MockTransport(handle), monkeypatch)
    assert sp.templates.list(provider="e2b") == TEMPLATES
    assert sp.templates.list()["providers"][0]["yours"] == "listed"
    assert [u.split("api.test")[-1] for u in urls] == ["/v1/templates?provider=e2b", "/v1/templates"]


@pytest.mark.anyio
async def test_async_client_lists_templates():
    async with AsyncSandboxPlease("sp-test", base_url="http://api.test") as sp:
        sp._client._transport = httpx.MockTransport(  # pyright: ignore[reportPrivateUsage]
            lambda request: httpx.Response(200, json=TEMPLATES if request.url.path == "/v1/templates" else {})
        )
        assert (await sp.templates.list(provider="e2b"))["data"][0]["name"] == "my-app"


def test_calls_a_sandbox_ended_only_when_the_api_says_so():
    booting = error_from_response(409, {"error": {"code": "device_booting", "message": "still booting"}})
    assert not isinstance(booting, SandboxEndedError)
    assert booting.code == "device_booting"
    assert isinstance(error_from_response(409, {"error": {"code": "sandbox_ended", "message": "x"}}), SandboxEndedError)


def test_rate_limit_says_how_long_to_wait():
    limited = error_from_response(
        429, {"error": {"code": "rate_limited", "message": "x", "details": {"retry_after_s": 12}}}
    )
    assert isinstance(limited, RateLimitError)
    assert limited.retry_after == 12


def test_exec_stream_error_keeps_the_events_code_hint_and_request_id():
    collector = ExecCollector(None, None)
    event = {
        "type": "error",
        "code": "internal",
        "message": "broke on our side",
        "hint": "Run it again",
        "request_id": "req_1",
    }
    with pytest.raises(SandboxPleaseError) as raised:
        collector.feed(json.dumps(event))
    assert not isinstance(raised.value, ProviderError)
    assert raised.value.status == 500
    assert raised.value.hint == "Run it again"
    assert raised.value.request_id == "req_1"
    assert isinstance(error_from_stream_event({"message": "e2b: boom"}), ProviderError)


def _build(status: str, **extra: object) -> dict[str, object]:
    unknown = ("started_at", "ended_at", "duration_s", "incremental", "exit_code", "installed_on", "install_error")
    return {
        "id": "bld_1",
        "sandbox_id": "sbx_1",
        "platform": "android",
        "status": status,
        "created_at": "2026-12-03T10:00:00Z",
        **dict.fromkeys(unknown),
        "cancel_reason": None,
        "error": None,
        **extra,
    }


def test_builds_send_the_api_field_names_and_read_the_build_its_list_log_and_cancel(
    monkeypatch: pytest.MonkeyPatch,
):
    requests: list[tuple[str, object]] = []
    listed = {"builds": [_build("running")], "builders": []}

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(
            (f"{request.method} {request.url.path}", json.loads(request.content) if request.content else None)
        )
        path = request.url.path
        if path == "/v1/sandboxes":
            return httpx.Response(201, json={"id": "sbx_1", "provider": "minisandbox"})
        if request.method == "POST" and path.endswith("/builds"):
            return httpx.Response(202, json={**_build("syncing"), "excluded": [".env"]})
        if path.endswith("/cancel"):
            return httpx.Response(200, json=_build("cancelled", cancel_reason="user"))
        if path.endswith("/logs"):
            return httpx.Response(200, text="BUILD SUCCESSFUL\n")
        if path.endswith("/builds"):
            return httpx.Response(200, json=listed)
        return httpx.Response(200, json=_build("running"))

    sbx = _client(httpx.MockTransport(handle), monkeypatch).sandboxes.create()
    started = sbx.builds.create(
        "ios", "/home/user/app", install="none", timeout=600, include_secrets=True, ios={"expo_app_dir": "apps/mobile"}
    )
    assert started.get("excluded") == [".env"]
    assert sbx.builds.get("bld_1")["status"] == "running"
    assert sbx.builds.list() == listed
    assert sbx.builds.logs("bld_1") == "BUILD SUCCESSFUL\n"
    assert sbx.builds.cancel("bld_1")["cancel_reason"] == "user"
    assert requests[1:] == [
        (
            "POST /v1/sandboxes/sbx_1/builds",
            {
                "platform": "ios",
                "path": "/home/user/app",
                "install": "none",
                "timeout_s": 600,
                "include_secrets": True,
                "ios": {"expo_app_dir": "apps/mobile"},
            },
        ),
        ("GET /v1/sandboxes/sbx_1/builds/bld_1", None),
        ("GET /v1/sandboxes/sbx_1/builds", None),
        ("GET /v1/sandboxes/sbx_1/builds/bld_1/logs", None),
        ("POST /v1/sandboxes/sbx_1/builds/bld_1/cancel", None),
    ]


def test_build_wait_returns_the_ended_build_or_raises_wait_timeout_without_cancelling(
    monkeypatch: pytest.MonkeyPatch,
):
    statuses = iter(["syncing", "running", "failed"])
    paths: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/v1/sandboxes":
            return httpx.Response(201, json={"id": "sbx_1", "provider": "minisandbox"})
        if request.url.path.endswith("/bld_1"):
            return httpx.Response(200, json=_build(next(statuses), errors=[], log_tail="x"))
        return httpx.Response(200, json=_build("running"))

    sbx = _client(httpx.MockTransport(handle), monkeypatch).sandboxes.create()
    assert sbx.builds.wait("bld_1", interval=0.001)["status"] == "failed"
    with pytest.raises(SandboxPleaseError) as raised:
        sbx.builds.wait("bld_2", timeout=0.02, interval=0.005)
    assert (raised.value.status, raised.value.code) == (0, "wait_timeout")
    assert not [p for p in paths if p.endswith("/cancel")]


def test_build_refusals_raise_typed_errors(monkeypatch: pytest.MonkeyPatch):
    refusals = iter([(422, "feature_not_supported"), (409, "build_busy")])

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/sandboxes":
            return httpx.Response(201, json={"id": "sbx_1", "provider": "e2b"})
        status, code = next(refusals)
        return httpx.Response(status, json={"error": {"code": code, "message": code}})

    sbx = _client(httpx.MockTransport(handle), monkeypatch).sandboxes.create()
    with pytest.raises(InvalidRequestError):
        sbx.builds.create("android", "/app")
    with pytest.raises(SandboxPleaseError) as busy:
        sbx.builds.create("android", "/app")
    assert (busy.value.status, busy.value.code) == (409, "build_busy")


@pytest.mark.anyio
async def test_async_client_builds_and_waits():
    statuses = iter(["running", "succeeded"])

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/sandboxes":
            return httpx.Response(201, json={"id": "sbx_1", "provider": "minisandbox"})
        if request.method == "POST":
            return httpx.Response(202, json={**_build("starting"), "excluded": []})
        return httpx.Response(200, json=_build(next(statuses), installed_on="dev_1"))

    async with AsyncSandboxPlease("sp-test", base_url="http://api.test") as sp:
        sp._client._transport = httpx.MockTransport(handle)  # pyright: ignore[reportPrivateUsage]
        sbx = await sp.sandboxes.create()
        started = await sbx.builds.create("android", "/app", android={"task": "assembleRelease"})
        done = await sbx.builds.wait(started["id"], interval=0.001)
    assert (done["status"], done["installed_on"]) == ("succeeded", "dev_1")


def _read_timeouts() -> tuple[list[tuple[str, float]], httpx.MockTransport]:
    seen: list[tuple[str, float]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append((f"{request.method} {request.url.path}", request.extensions["timeout"]["read"]))
        if json.loads(request.content or b"{}").get("count"):
            return httpx.Response(201, json={"data": [{"id": "sbx_1", "provider": "e2b"}]})
        return httpx.Response(201, json={"id": "sbx_1", "provider": "e2b"})

    return seen, httpx.MockTransport(handle)


@pytest.mark.parametrize(
    ("options", "create_timeout", "other_timeout"), [({}, 120.0, 60.0), ({"timeout": 30.0}, 30.0, 30.0)]
)
def test_create_waits_120_s_unless_the_client_timeout_is_set(
    options: dict[str, Any], create_timeout: float, other_timeout: float
):
    seen, transport = _read_timeouts()
    sp = SandboxPlease("sp-test", base_url="http://api.test", **options)
    sp._client._transport = transport  # pyright: ignore[reportPrivateUsage]
    sp.sandboxes.create()
    sp.sandboxes.create(count=1)
    sp.sandboxes.get("sbx_1")
    assert seen == [
        ("POST /v1/sandboxes", create_timeout),
        ("POST /v1/sandboxes", create_timeout),
        ("GET /v1/sandboxes/sbx_1", other_timeout),
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("options", "create_timeout", "other_timeout"), [({}, 120.0, 60.0), ({"timeout": 30.0}, 30.0, 30.0)]
)
async def test_async_create_waits_120_s_unless_the_client_timeout_is_set(
    options: dict[str, Any], create_timeout: float, other_timeout: float
):
    seen, transport = _read_timeouts()
    async with AsyncSandboxPlease("sp-test", base_url="http://api.test", **options) as sp:
        sp._client._transport = transport  # pyright: ignore[reportPrivateUsage]
        await sp.sandboxes.create()
        await sp.sandboxes.create(count=1)
        await sp.sandboxes.get("sbx_1")
    assert seen == [
        ("POST /v1/sandboxes", create_timeout),
        ("POST /v1/sandboxes", create_timeout),
        ("GET /v1/sandboxes/sbx_1", other_timeout),
    ]
