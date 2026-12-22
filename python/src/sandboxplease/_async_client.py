from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from types import TracebackType
from typing import Any, cast, overload
from urllib.parse import quote

import httpx

from ._errors import SandboxPleaseError, surface, surface_async
from ._shared import (
    BUILD_CREATE_TIMEOUT,
    BUILD_ENDED,
    CREATE_TIMEOUT,
    DEFAULT_TIMEOUT,
    USER_AGENT,
    ExecCollector,
    OutputCallback,
    backoff_delay,
    boot_delay,
    build_body,
    build_wait_timeout,
    connection_error,
    create_body,
    exec_body,
    live_view_body,
    raise_for_status,
    resolve_config,
    should_retry,
)
from ._types import (
    AndroidBuildOptions,
    AnyExecOptions,
    AnyProviderOptions,
    Build,
    BuildList,
    BuildPlatform,
    CustomSize,
    DeviceKey,
    DeviceRequest,
    ExecResult,
    GpuRequest,
    IosBuildOptions,
    LiveViewKind,
    ProviderPreferences,
)
from ._wire import (
    BaseImage,
    Catalog,
    Device,
    Fallback,
    FileEntry,
    Gpu,
    KeyInfo,
    KillAllResult,
    LiveViewLink,
    NetworkPolicy,
    Quote,
    Region,
    SandboxInfo,
    SandboxSize,
    Snapshot,
    TemplateList,
)


class _AsyncHttp:
    def __init__(
        self, client: httpx.AsyncClient, max_retries: int, device_boot_timeout: float, create_timeout: float
    ) -> None:
        self.client = client
        self.max_retries = max_retries
        self.device_boot_timeout = device_boot_timeout
        self.create_timeout = create_timeout

    async def request(self, method: str, path: str, *, retry: bool = False, **kwargs: Any) -> httpx.Response:
        retries = self.max_retries if retry else 0
        attempt = 0
        while True:
            try:
                res = await self.client.request(method, path, **kwargs)
            except httpx.TransportError as e:
                if attempt >= retries:
                    raise connection_error(method, path, str(self.client.base_url), e) from e
                await asyncio.sleep(backoff_delay(attempt, None))
            else:
                if not should_retry(res, attempt, retries):
                    raise_for_status(res)
                    return res
                await asyncio.sleep(backoff_delay(attempt, res.headers.get("retry-after")))
            attempt += 1

    async def json(self, method: str, path: str, *, retry: bool = False, **kwargs: Any) -> Any:
        return (await self.request(method, path, retry=retry, **kwargs)).json()


class AsyncFiles:
    def __init__(self, http: _AsyncHttp, sandbox_id: str) -> None:
        self._http = http
        self._path = f"/v1/sandboxes/{sandbox_id}/files"

    @surface_async
    async def write(self, path: str, content: str | bytes) -> None:
        """Create or overwrite a file; parent directories are created."""
        data = content.encode() if isinstance(content, str) else content
        await self._http.request("PUT", self._path, retry=True, params={"path": path}, content=data)

    @surface_async
    async def read(self, path: str) -> str:
        return (await self.read_bytes(path)).decode()

    @surface_async
    async def read_bytes(self, path: str) -> bytes:
        return (await self._http.request("GET", self._path, retry=True, params={"path": path})).content

    @surface_async
    async def list(self, path: str) -> list[FileEntry]:
        return (await self._http.json("GET", f"{self._path}?path={quote(path)}&list", retry=True))["data"]


class AsyncPorts:
    def __init__(self, http: _AsyncHttp, sandbox_id: str) -> None:
        self._http = http
        self._path = f"/v1/sandboxes/{sandbox_id}/ports"

    @surface_async
    async def url(self, port: int) -> str:
        """Public URL that reaches ``port`` inside the sandbox. Needs a provider with the ``ports`` feature."""
        return (await self._http.json("GET", f"{self._path}/{port}", retry=True))["url"]


class AsyncBuilds:
    """Android and iOS app builds from source in the sandbox, installed on its device. Only Minitap Machines
    sandboxes build apps: a sandbox with devices runs there, or create it with ``sandbox="minisandbox"``. A builder
    bills per started minute from its first build until 10 minutes without a build; ``list()`` shows its price and
    cost."""

    def __init__(self, http: _AsyncHttp, sandbox_id: str) -> None:
        self._http = http
        self._path = f"/v1/sandboxes/{sandbox_id}/builds"

    @surface_async
    async def create(
        self,
        platform: BuildPlatform,
        path: str,
        *,
        install: str | None = None,
        clean: bool | None = None,
        timeout: int | None = None,
        include: list[str] | None = None,
        include_secrets: bool | None = None,
        replace: bool | None = None,
        android: AndroidBuildOptions | None = None,
        ios: IosBuildOptions | None = None,
    ) -> Build:
        """Start a build of the project folder ``path`` inside the sandbox and return at once, while it runs.

        ``install`` is ``"auto"`` (default: the sandbox's device of that platform, when it has exactly one),
        ``"none"`` or a device id. ``timeout`` stops the build after that many seconds (60 to 3600, default 1800).
        ``include`` lists globs to send even if they look secret or ``.gitignore`` skips them; ``include_secrets``
        sends every secret-like file. ``replace=True`` cancels the build running on this platform instead of raising
        ``build_busy``. ``android`` and ``ios`` pick what to build. Wait for it with ``wait(build["id"])``.
        """
        body = build_body(platform, path, install, clean, timeout, include, include_secrets, replace, android, ios)
        return await self._http.json("POST", self._path, json=body, timeout=BUILD_CREATE_TIMEOUT)

    @surface_async
    async def get(self, build_id: str) -> Build:
        """The build, with its compiler ``errors`` and ``log_tail`` once it ended."""
        return await self._http.json("GET", f"{self._path}/{quote(build_id, safe='')}", retry=True)

    @surface_async
    async def list(self) -> BuildList:
        """The sandbox's builds, newest first, and its builders with their price and cost."""
        return await self._http.json("GET", self._path, retry=True)

    @surface_async
    async def logs(self, build_id: str) -> str:
        """The full log of an ended build. A running build raises with code ``build_running``: ``wait()`` first."""
        return (await self._http.request("GET", f"{self._path}/{quote(build_id, safe='')}/logs", retry=True)).text

    @surface_async
    async def cancel(self, build_id: str) -> Build:
        return await self._http.json("POST", f"{self._path}/{quote(build_id, safe='')}/cancel", retry=True)

    @surface_async
    async def wait(self, build_id: str, *, timeout: float = 2700.0, interval: float = 3.0) -> Build:
        """Read the build every ``interval`` seconds until it ended, and return it.

        After ``timeout`` seconds it raises a ``SandboxPleaseError`` with code ``wait_timeout`` and leaves the build
        running.
        """
        deadline = time.monotonic() + timeout
        while True:
            build = await self.get(build_id)
            if build["status"] in BUILD_ENDED:
                return build
            if time.monotonic() + interval > deadline:
                raise build_wait_timeout(build_id, build["status"], timeout)
            await asyncio.sleep(interval)


class AsyncDevices(list[Device]):
    """The devices attached to a sandbox, as a list, with calls that drive one live.

    Coordinates are pixels of the device's screenshot. While a device is still booting, each call retries until the
    client's ``device_boot_timeout``, then raises the ``device_booting`` error.
    """

    def __init__(self, http: _AsyncHttp, sandbox_id: str, devices: list[Device]) -> None:
        super().__init__(devices)
        self._http = http
        self._path = f"/v1/sandboxes/{sandbox_id}/devices"

    @surface_async
    async def screenshot(self, device_id: str) -> bytes:
        """The device's current screen as image bytes (PNG)."""
        path = f"{self._path}/{quote(device_id, safe='')}/screen"
        return (await self._when_booted(lambda: self._http.request("GET", path, retry=True))).content

    @surface_async
    async def tap(self, device_id: str, x: float, y: float) -> None:
        """Tap at (``x``, ``y``)."""
        await self._input(device_id, {"type": "tap", "x": x, "y": y})

    @surface_async
    async def swipe(self, device_id: str, x1: float, y1: float, x2: float, y2: float) -> None:
        """Swipe from (``x1``, ``y1``) to (``x2``, ``y2``)."""
        await self._input(device_id, {"type": "swipe", "x1": x1, "y1": y1, "x2": x2, "y2": y2})

    @surface_async
    async def type(self, device_id: str, text: str) -> None:
        """Type ``text`` (1 to 1000 characters) into the focused field."""
        await self._input(device_id, {"type": "text", "text": text})

    @surface_async
    async def key(self, device_id: str, key: DeviceKey) -> None:
        """Press a key. ``"back"`` exists on Android only."""
        await self._input(device_id, {"type": "key", "key": key})

    async def _input(self, device_id: str, body: dict[str, Any]) -> None:
        path = f"{self._path}/{quote(device_id, safe='')}/input"
        await self._when_booted(lambda: self._http.request("POST", path, json=body))

    async def _when_booted(self, request: Callable[[], Awaitable[httpx.Response]]) -> httpx.Response:
        waited = 0.0
        attempt = 0
        while True:
            try:
                return await request()
            except SandboxPleaseError as e:
                delay = boot_delay(e, attempt, waited, self._http.device_boot_timeout)
                if not delay:
                    raise
                await asyncio.sleep(delay)
                waited += delay
                attempt += 1


class AsyncSandbox:
    """A running sandbox. Use it as an async context manager to kill it automatically."""

    def __init__(self, http: _AsyncHttp, info: SandboxInfo) -> None:
        self._http = http
        self.id: str = info["id"]
        self.info = info
        self.files = AsyncFiles(http, self.id)
        self.ports = AsyncPorts(http, self.id)
        self.builds = AsyncBuilds(http, self.id)

    @property
    def provider(self) -> str:
        """Provider the router picked, e.g. ``"e2b"``."""
        return self.info["provider"]

    @property
    def fallback(self) -> Fallback | None:
        """Set when the first choice did not serve it, e.g. ``{"from": "e2b", "reason": "plan_limit"}``."""
        fallback = self.info.get("fallback")
        return cast(Fallback, fallback) if isinstance(fallback, dict) else None

    @property
    def devices(self) -> AsyncDevices:
        """Mobile devices attached at create, empty when none were asked: a list of them that also takes screenshots
        and sends taps, swipes, text and keys. A pause releases them; a resume boots new ones of the same kinds.

        >>> png = await sbx.devices.screenshot("dev_1")
        >>> await sbx.devices.tap("dev_1", 540, 1200)
        """
        return AsyncDevices(self._http, self.id, self.info.get("devices") or [])

    @property
    def region(self) -> Region | None:
        """Region the sandbox runs in: the requested ``provider.region``, else the provider's default."""
        return self.info.get("region")

    @property
    def size(self) -> SandboxSize:
        return self.info["size"]

    @property
    def gpu(self) -> Gpu | None:
        """GPUs attached at create, ``None`` without."""
        return self.info.get("gpu")

    @property
    def price_per_hour(self) -> float:
        """List price in USD per hour, billed per second, GPUs included."""
        return self.info["price_per_hour"]

    @property
    def device_price_per_minute(self) -> float:
        """USD per started minute for the attached devices together, 0 without devices."""
        return self.info.get("device_price_per_minute") or 0.0

    @property
    def cold_start_ms(self) -> int:
        """Milliseconds from the create request to a sandbox ready to exec."""
        return self.info["cold_start_ms"]

    @property
    def provider_sandbox_id(self) -> str:
        """The sandbox's id at its provider: pass it to the vendor's SDK for features SandboxPlease does not route."""
        return self.info["provider_sandbox_id"]

    @property
    def provider_metadata(self) -> dict[str, Any]:
        """Non-secret fields of the provider's create response, e.g. E2B's ``sandboxID`` and ``domain``."""
        return self.info["provider_metadata"]

    @property
    def status(self) -> str:
        return self.info["status"]

    @property
    def from_snapshot(self) -> str | None:
        """Id of the snapshot the sandbox started from, ``None`` otherwise."""
        return self.info.get("from_snapshot")

    @property
    def network(self) -> NetworkPolicy:
        """The network policy the provider enforces, ``"allow-all"`` unless the create locked it down."""
        return self.info.get("network") or "allow-all"

    @property
    def idle_timeout(self) -> int | None:
        """Seconds without a call before the sandbox is killed, ``None`` when off."""
        return self.info.get("idle_timeout")

    @property
    def cost(self) -> float:
        """USD billed so far, devices included."""
        return self.info.get("cost") or 0.0

    @property
    def expires_at(self) -> str | None:
        """When the timeout kills the sandbox (ISO 8601), ``None`` when it runs until killed."""
        return self.info.get("expires_at")

    @property
    def end_reason(self) -> str | None:
        """Why the sandbox ended (``killed``, ``lifetime_limit``, ``idle``...), ``None`` while it runs."""
        return self.info.get("end_reason")

    @surface_async
    async def exec(
        self,
        cmd: str,
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout: int | None = None,
        exec_options: AnyExecOptions | None = None,
        check: bool = False,
        on_stdout: OutputCallback | None = None,
        on_stderr: OutputCallback | None = None,
    ) -> ExecResult:
        """Run a shell command and wait for it to finish.

        ``timeout`` is in seconds. ``on_stdout``/``on_stderr`` receive output as it streams.
        ``exec_options`` passes native command fields, e.g. ``{"vercel": {"sudo": True}}``.
        With ``check=True`` a non-zero exit raises ``CommandError``.

        >>> (await sbx.exec("python3 -c 'print(1 + 1)'", check=True)).stdout
        '2\\n'
        """
        collector = ExecCollector(on_stdout, on_stderr)
        body = exec_body(cmd, cwd, env, timeout, exec_options)
        path = f"/v1/sandboxes/{self.id}/exec"
        try:
            async with self._http.client.stream("POST", path, json=body, timeout=None) as res:
                if not res.is_success:
                    await res.aread()
                    raise_for_status(res)
                async for line in res.aiter_lines():
                    collector.feed(line)
        except httpx.TransportError as e:
            raise connection_error("POST", path, str(self._http.client.base_url), e) from e
        return collector.result(cmd, check)

    @surface_async
    async def pause(self) -> None:
        """Pause billing and freeze the sandbox. Needs a provider with the ``pause`` feature. Mobile devices cannot
        keep their state: a pause releases them and ``resume()`` boots new ones of the same kinds."""
        self.info = await self._http.json("POST", f"/v1/sandboxes/{self.id}/pause")

    @surface_async
    async def resume(self) -> None:
        self.info = await self._http.json("POST", f"/v1/sandboxes/{self.id}/resume")

    @surface_async
    async def snapshot(self) -> Snapshot:
        """Copy the sandbox, which keeps running, to start new sandboxes from with ``create(from_snapshot=...)``.

        Needs a provider with the ``fork`` or ``snapshot`` feature. The snapshot expires after 7 days.
        """
        return await self._http.json("POST", f"/v1/sandboxes/{self.id}/snapshot")

    @surface_async
    async def live_view(
        self, kind: LiveViewKind | None = None, view_only: bool = False, device_id: str | None = None
    ) -> LiveViewLink:
        """A link for a person to watch and control the sandbox's desktop, only its browser (``kind="browser"``), or
        one of its mobile devices (``device_id``, an id from ``sbx.devices``), live in their web browser. Give it to
        the human: it works for an hour and anyone with it sees the screen; ``view_only=True`` lets them watch without
        mouse, keyboard, tap or swipe. ``kind`` defaults to ``"device"`` with a ``device_id``, else ``"desktop"``.

        A desktop needs a sandbox created with ``provider={"require": ["live_view"]}``, or with the desktop template
        the catalog names.
        """
        body = live_view_body(kind, view_only, device_id)
        return await self._http.json("POST", f"/v1/sandboxes/{self.id}/live-view", retry=True, json=body)

    @surface_async
    async def kill(self) -> None:
        """Stop the sandbox and its billing. Safe to call twice."""
        self.info = await self._http.json("DELETE", f"/v1/sandboxes/{self.id}", retry=True)

    async def __aenter__(self) -> AsyncSandbox:
        return self

    async def __aexit__(self, *_: object) -> None:
        if self.status != "killed":
            await self.kill()


class AsyncSandboxes:
    def __init__(self, http: _AsyncHttp) -> None:
        self._http = http

    @overload
    async def create(
        self,
        sandbox: str = "auto",
        *,
        size: str | CustomSize | None = None,
        provider: ProviderPreferences | None = None,
        timeout: int | None = None,
        idle_timeout: int | None = None,
        template: str | None = None,
        env: dict[str, str] | None = None,
        provider_options: AnyProviderOptions | None = None,
        devices: list[DeviceRequest] | None = None,
        gpu: GpuRequest | None = None,
        network: NetworkPolicy | None = None,
        from_snapshot: str | None = None,
        count: None = None,
    ) -> AsyncSandbox: ...

    @overload
    async def create(
        self,
        sandbox: str = "auto",
        *,
        size: str | CustomSize | None = None,
        provider: ProviderPreferences | None = None,
        timeout: int | None = None,
        idle_timeout: int | None = None,
        template: str | None = None,
        env: dict[str, str] | None = None,
        provider_options: AnyProviderOptions | None = None,
        devices: list[DeviceRequest] | None = None,
        gpu: GpuRequest | None = None,
        network: NetworkPolicy | None = None,
        from_snapshot: str | None = None,
        count: int,
    ) -> list[AsyncSandbox]: ...

    @surface_async
    async def create(
        self,
        sandbox: str = "auto",
        *,
        size: str | CustomSize | None = None,
        provider: ProviderPreferences | None = None,
        timeout: int | None = None,
        idle_timeout: int | None = None,
        template: str | None = None,
        env: dict[str, str] | None = None,
        provider_options: AnyProviderOptions | None = None,
        devices: list[DeviceRequest] | None = None,
        gpu: GpuRequest | None = None,
        network: NetworkPolicy | None = None,
        from_snapshot: str | None = None,
        count: int | None = None,
    ) -> AsyncSandbox | list[AsyncSandbox]:
        """Start a sandbox on the best provider for the request.

        ``sandbox`` is ``"auto"``, a provider (``"e2b"``) or a provider and size (``"e2b/large"``);
        ``timeout`` is the lifetime in seconds; ``idle_timeout`` kills it after that many seconds without a call on
        it (a command counts until it ends). ``provider_options`` passes native create fields per
        provider, e.g. ``{"e2b": {"metadata": {"team": "ml"}}}``; only the picked provider's entry is sent.
        ``devices`` attaches cloud mobile devices, e.g. ``[{"kind": "android_phone"}]``, driven from inside the
        sandbox with Minitap Machines' device tool: at most 3 per sandbox (more raises ``InvalidRequestError``) and
        10 attached at once per workspace (more raises ``DeviceLimitError``); contact support for more. Only
        Minitap Machines sandboxes take devices: the sandbox runs on ``minisandbox``, and naming another provider
        raises ``InvalidRequestError``. Private beta: raises
        ``FeatureNotLiveError`` until your account is in.
        ``gpu`` attaches GPUs, e.g. ``{"type": "H100", "count": 2}``: the sandbox runs on the cheapest provider
        offering them, billed on credits at its list price per GPU-hour (offers: ``catalog()`` ``gpus``).
        ``network`` locks the sandbox's network down: ``"deny-all"`` or ``{"allow": ["pypi.org", "*.github.com"]}``;
        only providers that enforce it are used.
        ``from_snapshot`` starts from a snapshot taken with ``sandbox.snapshot()``, on its provider, size and region.
        ``count`` starts that many sandboxes (1 to 20) and returns them as a list: all of them, or none.
        Retries are safe: each call carries an idempotency key, so a retried request never starts a
        second sandbox.
        """
        body = create_body(
            sandbox,
            size,
            provider,
            timeout,
            template,
            env,
            provider_options,
            devices,
            network,
            from_snapshot,
            count,
            gpu,
            idle_timeout,
        )
        headers = {"idempotency-key": str(uuid.uuid4())}
        created = await self._http.json(
            "POST", "/v1/sandboxes", retry=True, json=body, headers=headers, timeout=self._http.create_timeout
        )
        if count is None:
            return AsyncSandbox(self._http, created)
        return [AsyncSandbox(self._http, info) for info in cast(list[SandboxInfo], created["data"])]

    @surface_async
    async def get(self, sandbox_id: str) -> AsyncSandbox:
        return AsyncSandbox(self._http, await self._http.json("GET", f"/v1/sandboxes/{sandbox_id}", retry=True))

    @surface_async
    async def list(self) -> list[AsyncSandbox]:
        """Sandboxes of this account that are still running or paused."""
        data = cast(list[SandboxInfo], (await self._http.json("GET", "/v1/sandboxes", retry=True))["data"])
        return [AsyncSandbox(self._http, info) for info in data]

    @surface_async
    async def kill_all(
        self, *, provider: str | None = None, key: str | None = None, older_than_hours: int | None = None
    ) -> KillAllResult:
        """Kill every running or paused sandbox this key reaches, in one call: for when your agent lost track of
        its sandboxes. ``provider``, ``key`` (an API key id) or ``older_than_hours`` (1 to 24: only sandboxes started
        that long ago) narrow it down."""
        params = {"provider": provider, "key": key, "older_than_hours": older_than_hours}
        body = {k: v for k, v in params.items() if v is not None}
        return cast(KillAllResult, await self._http.json("POST", "/v1/sandboxes/kill-all", retry=True, json=body))


class AsyncTemplates:
    def __init__(self, http: _AsyncHttp) -> None:
        self._http = http

    @surface
    async def list(self, provider: str | None = None) -> TemplateList:
        """The templates each provider takes: sandboxplease/base, the provider's public ones, and yours on your key."""
        path = f"/v1/templates?provider={quote(provider, safe='')}" if provider else "/v1/templates"
        return await self._http.json("GET", path, retry=True)


class AsyncSnapshots:
    def __init__(self, http: _AsyncHttp) -> None:
        self._http = http

    @surface_async
    async def get(self, snapshot_id: str) -> Snapshot:
        return await self._http.json("GET", f"/v1/snapshots/{snapshot_id}", retry=True)

    @surface_async
    async def delete(self, snapshot_id: str) -> Snapshot:
        """Delete the snapshot and bill its storage. Safe to call twice."""
        return await self._http.json("DELETE", f"/v1/snapshots/{snapshot_id}", retry=True)

    @surface_async
    async def list(self) -> list[Snapshot]:
        """Snapshots of this account that are ready to start sandboxes from."""
        return (await self._http.json("GET", "/v1/snapshots", retry=True))["data"]


class AsyncSandboxPlease:
    """Async SandboxPlease client. With ``SANDBOXPLEASE_API_KEY`` set, ``AsyncSandboxPlease()`` needs no arguments.

    ``base_url`` defaults to ``SANDBOXPLEASE_BASE_URL``, then https://api.sandboxplease.com. ``timeout`` is in
    seconds per request, default 60; a sandbox create waits 120 unless you set ``timeout``. Safe requests retry
    ``max_retries`` times on 429, 5xx and network errors.
    ``device_boot_timeout`` is the seconds ``sandbox.devices`` calls wait for a device still booting.
    """

    @surface
    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 2,
        device_boot_timeout: float = 60.0,
    ) -> None:
        key, url = resolve_config(api_key, base_url)
        self._client = httpx.AsyncClient(
            base_url=url, headers={"authorization": f"Bearer {key}", "user-agent": USER_AGENT}, timeout=timeout
        )
        self._http = _AsyncHttp(
            self._client, max_retries, device_boot_timeout, CREATE_TIMEOUT if timeout == DEFAULT_TIMEOUT else timeout
        )
        self.sandboxes = AsyncSandboxes(self._http)
        self.snapshots = AsyncSnapshots(self._http)
        self.templates = AsyncTemplates(self._http)

    @surface_async
    async def quote(
        self,
        sandbox: str = "auto",
        *,
        size: str | CustomSize | None = None,
        provider: ProviderPreferences | None = None,
        timeout: int | None = None,
        idle_timeout: int | None = None,
        template: str | None = None,
        provider_options: AnyProviderOptions | None = None,
        devices: list[DeviceRequest] | None = None,
        gpu: GpuRequest | None = None,
        network: NetworkPolicy | None = None,
        duration: int | None = None,
    ) -> Quote:
        """What ``sandboxes.create()`` with the same arguments would run and cost, without starting anything.

        Same as ``SandboxPlease.quote``.
        """
        body = create_body(
            sandbox,
            size,
            provider,
            timeout,
            template,
            None,
            provider_options,
            devices,
            network,
            gpu=gpu,
            idle_timeout=idle_timeout,
        )
        if duration is not None:
            body["duration"] = duration
        return await self._http.json("POST", "/v1/quote", retry=True, json=body)

    @surface_async
    async def catalog(self) -> Catalog:
        """Every provider with its sizes, prices, features and live latency."""
        return await self._http.json("GET", "/v1/catalog", retry=True)

    @surface_async
    async def key(self) -> KeyInfo:
        """This key's account balance and what is left of its credit limit this period. Check it before a long job."""
        return await self._http.json("GET", "/v1/key", retry=True)

    @surface_async
    async def base_image(self) -> BaseImage:
        """``sandboxplease/base`` on every provider: how it gets there, whether it runs there now, its last verify."""
        return await self._http.json("GET", "/v1/catalog/base-image", retry=True)

    async def close(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> AsyncSandboxPlease:
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        await self.close()
