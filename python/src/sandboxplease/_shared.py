from __future__ import annotations

import json
import os
import random
from collections.abc import Callable
from importlib.metadata import version
from typing import Any

import httpx

from ._errors import (
    APIConnectionError,
    AuthenticationError,
    CommandError,
    InvalidRequestError,
    SandboxPleaseError,
    error_from_response,
    error_from_stream_event,
)
from ._types import (
    AndroidBuildOptions,
    AnyExecOptions,
    AnyProviderOptions,
    BuildPlatform,
    CustomSize,
    DeviceRequest,
    ExecResult,
    GpuRequest,
    IosBuildOptions,
    LiveViewKind,
    ProviderPreferences,
)
from ._wire import (
    NetworkPolicy,
)

DEFAULT_BASE_URL = "https://api.sandboxplease.com"
DEFAULT_TIMEOUT = 60.0
CREATE_TIMEOUT = 120.0
"""Seconds a sandbox create waits by default: above the API's 100 s create budget, which spans provider fallbacks."""
USER_AGENT = f"sandboxplease-python/{version('sandboxplease')}"
OutputCallback = Callable[[str], object]
RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})


def resolve_config(api_key: str | None, base_url: str | None) -> tuple[str, str]:
    key = api_key or os.environ.get("SANDBOXPLEASE_API_KEY")
    if not key:
        raise AuthenticationError(
            0,
            "missing_api_key",
            "No API key found",
            hint="Create one at https://sandboxplease.com/settings/keys, then `export SANDBOXPLEASE_API_KEY=sp-v1-...` "
            "or pass SandboxPlease(api_key=...)",
            docs_url="https://sandboxplease.com/docs#quickstart",
        )
    url = base_url or os.environ.get("SANDBOXPLEASE_BASE_URL") or DEFAULT_BASE_URL
    return key, url.rstrip("/")


def backoff_delay(attempt: int, retry_after: str | None) -> float:
    """Seconds to wait before retry ``attempt`` (0-based): Retry-After if sent, else jittered exponential."""
    if retry_after:
        try:
            return min(float(retry_after), 30.0)
        except ValueError:
            pass
    base = min(0.5 * 2**attempt, 8.0)
    return base / 2 + random.random() * (base / 2)


def boot_delay(error: SandboxPleaseError, attempt: int, waited: float, boot_timeout: float) -> float:
    """Seconds to wait before retrying a call to a device still booting, 0 to give up and raise ``error``."""
    if error.code != "device_booting":
        return 0.0
    return max(min(0.5 * 2**attempt, 4.0, boot_timeout - waited), 0.0)


def should_retry(res: httpx.Response, attempt: int, max_retries: int) -> bool:
    return attempt < max_retries and res.status_code in RETRYABLE_STATUS


def connection_error(method: str, path: str, base_url: str, error: httpx.TransportError) -> APIConnectionError:
    if isinstance(error, httpx.TimeoutException):
        return APIConnectionError(
            0,
            "timeout",
            f"{method} {path} got no response in time",
            hint="Raise the client timeout: SandboxPlease(timeout=120)",
        )
    return APIConnectionError(
        0,
        "connection_error",
        f"Could not reach {base_url}: {error}",
        hint="Check your network, or SANDBOXPLEASE_BASE_URL if you point the SDK at another server",
    )


def create_body(
    sandbox: str,
    size: str | CustomSize | None,
    provider: ProviderPreferences | None,
    timeout: int | None,
    template: str | None,
    env: dict[str, str] | None,
    provider_options: AnyProviderOptions | None = None,
    devices: list[DeviceRequest] | None = None,
    network: NetworkPolicy | None = None,
    from_snapshot: str | None = None,
    count: int | None = None,
    gpu: GpuRequest | None = None,
    idle_timeout: int | None = None,
) -> dict[str, Any]:
    body = {
        "sandbox": sandbox,
        "size": size,
        "provider": provider,
        "timeout": timeout,
        "idle_timeout": idle_timeout,
        "template": template,
        "env": env,
        "provider_options": provider_options,
        "devices": devices,
        "gpu": gpu,
        "network": network,
        "from_snapshot": from_snapshot,
        "count": count,
    }
    return {k: v for k, v in body.items() if v is not None}


def exec_body(
    cmd: str,
    cwd: str | None,
    env: dict[str, str] | None,
    timeout: int | None,
    exec_options: AnyExecOptions | None = None,
) -> dict[str, Any]:
    body = {"cmd": cmd, "cwd": cwd, "env": env, "timeout": timeout, "exec_options": exec_options, "stream": True}
    return {k: v for k, v in body.items() if v is not None}


BUILD_ENDED = frozenset({"succeeded", "failed", "cancelled", "timed_out", "lost"})
BUILD_CREATE_TIMEOUT = 900.0
"""Seconds a build create may take: the API sends the project's source to the builder before it answers."""


def build_body(
    platform: BuildPlatform,
    path: str,
    install: str | None,
    clean: bool | None,
    timeout: int | None,
    include: list[str] | None,
    include_secrets: bool | None,
    replace: bool | None,
    android: AndroidBuildOptions | None,
    ios: IosBuildOptions | None,
) -> dict[str, Any]:
    body = {
        "platform": platform,
        "path": path,
        "install": install,
        "clean": clean,
        "timeout_s": timeout,
        "include": include,
        "include_secrets": include_secrets,
        "replace": replace,
        "android": android,
        "ios": ios,
    }
    return {k: v for k, v in body.items() if v is not None}


def live_view_body(kind: LiveViewKind | None, view_only: bool, device_id: str | None) -> dict[str, Any]:
    kind = kind or ("device" if device_id is not None else "desktop")
    if (kind == "device") != (device_id is not None):
        raise InvalidRequestError(
            0,
            "invalid_request",
            "A device live view needs a device_id" if device_id is None else f"A {kind} live view takes no device_id",
            hint='Pass kind="device" with the device_id of a device in sbx.devices, or neither',
        )
    body: dict[str, Any] = {"kind": kind, "view_only": view_only}
    if device_id is not None:
        body["device_id"] = device_id
    return body


def build_wait_timeout(build_id: str, status: str, timeout: float) -> SandboxPleaseError:
    return SandboxPleaseError(
        0,
        "wait_timeout",
        f"Build {build_id} is still {status} after {timeout:g}s",
        hint="The build keeps running: wait for it again, or cancel it with builds.cancel(build_id)",
    )


def raise_for_status(res: httpx.Response) -> None:
    if res.is_success:
        return
    try:
        body = res.json()
    except ValueError:
        body = None
    raise error_from_response(res.status_code, body, res.headers.get("x-request-id"))


class ExecCollector:
    def __init__(self, on_stdout: OutputCallback | None, on_stderr: OutputCallback | None) -> None:
        self._stdout: list[str] = []
        self._stderr: list[str] = []
        self._exit_code = -1
        self._on_stdout = on_stdout
        self._on_stderr = on_stderr

    def feed(self, line: str) -> None:
        if not line.strip():
            return
        event: dict[str, Any] = json.loads(line)
        kind = event["type"]
        if kind == "stdout":
            self._stdout.append(event["data"])
            if self._on_stdout:
                self._on_stdout(event["data"])
        elif kind == "stderr":
            self._stderr.append(event["data"])
            if self._on_stderr:
                self._on_stderr(event["data"])
        elif kind == "exit":
            self._exit_code = event["exit_code"]
        elif kind == "error":
            raise error_from_stream_event(event)

    def result(self, cmd: str, check: bool) -> ExecResult:
        result = ExecResult("".join(self._stdout), "".join(self._stderr), self._exit_code)
        if check and result.exit_code != 0:
            raise CommandError(cmd, result.exit_code, result.stdout, result.stderr)
        return result
