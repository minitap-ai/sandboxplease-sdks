"""OpenAI Agents SDK sandbox client backed by SandboxPlease.

Install the extra, then pass the client to ``RunConfig``:

    pip install 'sandboxplease[openai-agents]'

``provider`` is optional. When it is empty, the SandboxPlease router picks a provider.
"""

from __future__ import annotations

import io
import math
import shlex
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal, cast, get_args
from urllib.parse import urlparse

from pydantic import ConfigDict, Field, ValidationError, field_validator

from ._async_client import AsyncSandbox, AsyncSandboxPlease
from ._capabilities import CapabilityRequirements, RequireName
from ._errors import NotFoundError, SandboxPleaseError
from ._types import CustomSize, ProviderPreferences
from ._wire import NetworkPolicy, Region

try:
    from agents.sandbox.entries import Mount
    from agents.sandbox.errors import (
        ConfigurationError,
        ErrorCode,
        ExecTimeoutError,
        ExecTransportError,
        ExposedPortUnavailableError,
        WorkspaceArchiveReadError,
        WorkspaceArchiveWriteError,
        WorkspaceReadNotFoundError,
        WorkspaceStartError,
        WorkspaceWriteTypeError,
    )
    from agents.sandbox.manifest import Manifest
    from agents.sandbox.session.base_sandbox_session import BaseSandboxSession
    from agents.sandbox.session.manager import Instrumentation
    from agents.sandbox.session.sandbox_client import BaseSandboxClient, BaseSandboxClientOptions
    from agents.sandbox.session.sandbox_session import SandboxSession
    from agents.sandbox.session.sandbox_session_state import SandboxSessionState
    from agents.sandbox.snapshot import SnapshotBase, SnapshotSpec, resolve_snapshot
    from agents.sandbox.types import ExecResult, ExposedPortEndpoint
    from agents.sandbox.util.tar_utils import UnsafeTarMemberError, validate_tar_bytes
    from agents.sandbox.workspace_paths import sandbox_path_str
except ImportError as exc:  # pragma: no cover - the extra is installed in CI and for users of this module
    raise ImportError(
        "sandboxplease.openai_agents requires the openai-agents extra. "
        "Install it with: pip install 'sandboxplease[openai-agents]'"
    ) from exc

__all__ = [
    "SandboxPleaseSandboxClient",
    "SandboxPleaseSandboxClientOptions",
    "SandboxPleaseSandboxSessionState",
]

_BACKEND_ID = "sandboxplease"
_REQUIRE_FIELDS = set(CapabilityRequirements.__annotations__)
_REQUIRE_NAMES = set(get_args(RequireName))


def _as_list(value: object) -> list[object] | None:
    if isinstance(value, list):
        return cast(list[object], value)
    return None


def _as_dict(value: object) -> dict[object, object] | None:
    if isinstance(value, dict):
        return cast(dict[object, object], value)
    return None


def _nonempty_strings(value: object, field_name: str) -> list[str]:
    items = _as_list(value)
    if not items:
        raise ValueError(f"{field_name} must be a non-empty list of strings")
    names: list[str] = []
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{field_name} must be a non-empty list of strings")
        names.append(item)
    return names


class SandboxPleaseSandboxClientOptions(BaseSandboxClientOptions):
    """Create options for a SandboxPlease sandbox.

    Unknown fields are rejected when the options object is built, before a session exists.
    Leave ``provider`` empty and the router picks a provider. ``order``, ``only``, ``ignore``,
    ``require``, ``sort``, ``region`` and ``allow_fallbacks`` are the router fields the API accepts.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid", frozen=True)

    type: Literal["sandboxplease"] = "sandboxplease"  # pyright: ignore[reportIncompatibleVariableOverride]
    provider: str | None = None
    size: str | dict[str, float] | None = None
    timeout: int | None = Field(default=None, gt=0)
    idle_timeout: int | None = Field(default=None, gt=0)
    template: str | None = None
    network: str | dict[str, list[str]] | None = None
    order: list[str] | None = None
    only: list[str] | None = None
    ignore: list[str] | None = None
    require: list[str] | dict[str, Any] | None = None
    sort: Literal["price", "latency"] | None = None
    region: Region | None = None
    allow_fallbacks: bool | None = None
    exposed_ports: tuple[int, ...] = ()

    @field_validator("provider", "template")
    @classmethod
    def _nonempty_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.strip():
            raise ValueError("must be a non-empty string")
        return value

    @field_validator("size", mode="before")
    @classmethod
    def _size(cls, value: object) -> object:
        if value is None or isinstance(value, str):
            if isinstance(value, str) and not value.strip():
                raise ValueError("size must be a non-empty name or {cpu, memory_gb}")
            return value
        raw = _as_dict(value)
        if raw is None or set(raw) != {"cpu", "memory_gb"}:
            raise ValueError("size object accepts only cpu and memory_gb")
        cpu = raw["cpu"]
        memory = raw["memory_gb"]
        if isinstance(cpu, bool) or isinstance(memory, bool) or not isinstance(cpu, int | float):
            raise ValueError("size.cpu must be a number greater than 0")
        if not isinstance(memory, int | float) or cpu <= 0 or memory <= 0:
            raise ValueError("size.cpu and size.memory_gb must be numbers greater than 0")
        return {"cpu": cpu, "memory_gb": memory}

    @field_validator("order", "only", "ignore", mode="before")
    @classmethod
    def _name_lists(cls, value: object) -> list[str] | None:
        if value is None:
            return None
        return _nonempty_strings(value, "routing list")

    @field_validator("require", mode="before")
    @classmethod
    def _require(cls, value: object) -> list[str] | dict[str, object] | None:
        if value is None:
            return None
        if isinstance(value, list):
            names = _nonempty_strings(cast(object, value), "require")
            unknown_names = sorted(set(names) - _REQUIRE_NAMES)
            if unknown_names:
                raise ValueError(f"unknown require names: {', '.join(unknown_names)}")
            return names
        raw = _as_dict(value)
        if not raw:
            raise ValueError("require must be a non-empty list of capability names or a capability map")
        keys = [key for key in raw if isinstance(key, str)]
        if len(keys) != len(raw):
            raise ValueError("require fields must be capability names")
        unknown = sorted(set(keys) - _REQUIRE_FIELDS)
        if unknown:
            raise ValueError(f"unknown require fields: {', '.join(unknown)}")
        return {key: raw[key] for key in keys}

    @field_validator("network", mode="before")
    @classmethod
    def _network(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            if value not in {"allow-all", "deny-all"}:
                raise ValueError('network must be "allow-all", "deny-all", or {"allow": [...]}')
            return value
        raw = _as_dict(value)
        if raw is None or set(raw) != {"allow"}:
            raise ValueError('network object accepts only {"allow": [hosts]}')
        hosts = _nonempty_strings(raw.get("allow"), "network.allow")
        return {"allow": hosts}

    @field_validator("exposed_ports", mode="before")
    @classmethod
    def _ports(cls, value: object) -> tuple[int, ...]:
        items = _as_list(value)
        if items is None and isinstance(value, tuple):
            items = list(cast(tuple[object, ...], value))
        if items is None:
            raise ValueError("exposed_ports must be a list of integers from 1 to 65535")
        ports: list[int] = []
        for item in items:
            if isinstance(item, bool) or not isinstance(item, int) or item < 1 or item > 65535:
                raise ValueError("exposed_ports entries must be integers from 1 to 65535")
            ports.append(item)
        if len(set(ports)) != len(ports):
            raise ValueError("exposed_ports must not contain duplicates")
        return tuple(ports)


class SandboxPleaseSandboxSessionState(SandboxSessionState):
    """Serializable SandboxPlease session. Credentials stay on the live client."""

    type: Literal["sandboxplease"] = "sandboxplease"  # pyright: ignore[reportIncompatibleVariableOverride]
    sandbox_id: str
    sandbox: str = "auto"
    size: str | dict[str, float] | None = None
    timeout: int | None = None
    idle_timeout: int | None = None
    template: str | None = None
    network: str | dict[str, list[str]] | None = None
    provider_preferences: dict[str, Any] | None = None


class _Session(BaseSandboxSession):
    state: SandboxPleaseSandboxSessionState  # pyright: ignore[reportIncompatibleVariableOverride]

    def __init__(
        self,
        *,
        state: SandboxPleaseSandboxSessionState,
        api: AsyncSandboxPlease,
        sandbox: AsyncSandbox,
    ) -> None:
        self.state = state  # pyright: ignore[reportIncompatibleVariableOverride]
        self._api = api
        self._sandbox = sandbox
        self._root_ready = False

    async def _ensure_backend_started(self) -> None:
        if self._sandbox.status == "paused":
            await self._sandbox.resume()
        if self._sandbox.status == "killed":
            raise WorkspaceStartError(
                path=Path(self.state.manifest.root),
                context={"backend": _BACKEND_ID, "sandbox_id": self.state.sandbox_id, "reason": "sandbox_killed"},
            )

    async def _prepare_backend_workspace(self) -> None:
        root = self.state.manifest.root
        result = await self.exec("mkdir", "-p", "--", root, shell=False)
        if not result.ok():
            raise WorkspaceStartError(
                path=Path(root),
                context={
                    "backend": _BACKEND_ID,
                    "exit_code": result.exit_code,
                    "stderr": result.stderr.decode("utf-8", errors="replace"),
                },
            )
        self._root_ready = True

    async def _shutdown_backend(self) -> None:
        await self.release()

    async def release(self) -> None:
        try:
            await self._sandbox.kill()
        except SandboxPleaseError as exc:
            if exc.code in {"not_found", "sandbox_ended"}:
                return
            raise WorkspaceStartError(
                path=Path(self.state.manifest.root),
                context={"backend": _BACKEND_ID, "op": "shutdown", "code": exc.code},
                cause=exc,
            ) from exc

    def mark_preserved(self, preserved: bool) -> None:
        self._set_start_state_preserved(preserved)

    async def running(self) -> bool:
        try:
            current = await self._api.sandboxes.get(self.state.sandbox_id)
        except NotFoundError:
            return False
        self._sandbox = current
        return current.status == "running"

    async def _exec_internal(self, *command: str | Path, timeout: float | None = None) -> ExecResult:
        argv = [str(part) for part in command]
        if not argv:
            return ExecResult(stdout=b"", stderr=b"", exit_code=0)
        env = await self.state.manifest.environment.resolve()
        try:
            result = await self._sandbox.exec(
                shlex.join(argv),
                cwd=self.state.manifest.root if self._root_ready else None,
                env=env or None,
                timeout=_command_timeout(timeout),
            )
        except SandboxPleaseError as exc:
            if exc.code == "deadline_exceeded":
                raise ExecTimeoutError(command=argv, timeout_s=timeout, cause=exc) from exc
            raise ExecTransportError(
                command=argv,
                context={"backend": _BACKEND_ID, "code": exc.code, "sandbox_id": self.state.sandbox_id},
                cause=exc,
            ) from exc
        return ExecResult(
            stdout=result.stdout.encode("utf-8"),
            stderr=result.stderr.encode("utf-8"),
            exit_code=result.exit_code,
        )

    async def read(self, path: Path, *, user: str | Any | None = None) -> io.IOBase:
        _reject_user("read", user)
        normalized = self.normalize_path(path)
        target = sandbox_path_str(normalized)
        try:
            payload = await self._sandbox.files.read_bytes(target)
        except NotFoundError as exc:
            raise WorkspaceReadNotFoundError(path=normalized, cause=exc) from exc
        except SandboxPleaseError as exc:
            raise WorkspaceArchiveReadError(
                path=normalized,
                context={"backend": _BACKEND_ID, "code": exc.code},
                cause=exc,
            ) from exc
        return io.BytesIO(payload)

    async def write(self, path: Path, data: io.IOBase, *, user: str | Any | None = None) -> None:
        _reject_user("write", user)
        normalized = self.normalize_path(path, for_write=True)
        payload = data.read()
        if isinstance(payload, str):
            payload = payload.encode("utf-8")
        if not isinstance(payload, bytes | bytearray):
            raise WorkspaceWriteTypeError(path=normalized, actual_type=type(payload).__name__)
        try:
            await self._sandbox.files.write(sandbox_path_str(normalized), bytes(payload))
        except SandboxPleaseError as exc:
            raise WorkspaceArchiveWriteError(
                path=normalized,
                context={"backend": _BACKEND_ID, "code": exc.code},
                cause=exc,
            ) from exc

    async def _resolve_exposed_port(self, port: int) -> ExposedPortEndpoint:
        try:
            url = await self._sandbox.ports.url(port)
        except SandboxPleaseError as exc:
            raise ExposedPortUnavailableError(
                port=port,
                exposed_ports=self.state.exposed_ports,
                reason="backend_unavailable",
                context={"backend": _BACKEND_ID, "code": exc.code},
                cause=exc,
            ) from exc
        return _endpoint(url, port, self.state.exposed_ports)

    async def persist_workspace(self) -> io.IOBase:
        root = self.state.manifest.root
        archive = f"/tmp/sandboxplease-{self.state.session_id.hex}.tar"
        excludes = [
            f"--exclude=./{rel.as_posix()}"
            for rel in sorted(self._persist_workspace_skip_relpaths(), key=lambda item: item.as_posix())
        ]
        result = await self.exec("tar", "-C", root, "-cf", archive, "--no-wildcards", *excludes, ".", shell=False)
        if not result.ok():
            raise WorkspaceArchiveReadError(
                path=Path(root),
                context={
                    "backend": _BACKEND_ID,
                    "stderr": result.stderr.decode("utf-8", errors="replace"),
                },
            )
        try:
            payload = await self._sandbox.files.read_bytes(archive)
        except SandboxPleaseError as exc:
            raise WorkspaceArchiveReadError(
                path=Path(root),
                context={"backend": _BACKEND_ID, "code": exc.code},
                cause=exc,
            ) from exc
        finally:
            try:
                await self.exec("rm", "-f", "--", archive, shell=False)
            except Exception:
                pass
        return io.BytesIO(payload)

    async def hydrate_workspace(self, data: io.IOBase) -> None:
        raw = data.read()
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        if not isinstance(raw, bytes | bytearray):
            raise WorkspaceWriteTypeError(path=Path(self.state.manifest.root), actual_type=type(raw).__name__)
        payload = bytes(raw)
        root = Path(self.state.manifest.root)
        try:
            validate_tar_bytes(payload, allow_external_symlink_targets=False)
        except UnsafeTarMemberError as exc:
            raise WorkspaceArchiveWriteError(
                path=root,
                context={"backend": _BACKEND_ID, "reason": "unsafe_tar_member"},
                cause=exc,
            ) from exc
        archive = f"/tmp/sandboxplease-{self.state.session_id.hex}.tar"
        try:
            await self._sandbox.files.write(archive, payload)
            result = await self.exec("mkdir", "-p", "--", root.as_posix(), shell=False)
            if result.ok():
                result = await self.exec("tar", "-C", root.as_posix(), "-xf", archive, shell=False)
        except SandboxPleaseError as exc:
            raise WorkspaceArchiveWriteError(
                path=root,
                context={"backend": _BACKEND_ID, "code": exc.code},
                cause=exc,
            ) from exc
        finally:
            try:
                await self.exec("rm", "-f", "--", archive, shell=False)
            except Exception:
                pass
        if not result.ok():
            raise WorkspaceArchiveWriteError(
                path=root,
                context={
                    "backend": _BACKEND_ID,
                    "stderr": result.stderr.decode("utf-8", errors="replace"),
                },
            )


def _command_timeout(timeout: float | None) -> int | None:
    if timeout is None:
        return None
    if timeout <= 0:
        return 1
    return max(1, math.ceil(timeout))


def _reject_user(op: Literal["read", "write"], user: object) -> None:
    if user is None:
        return
    name = getattr(user, "name", user)
    raise ConfigurationError(
        message=f"SandboxPlease sandbox sessions do not take a sandbox-local user; call {op} without user",
        error_code=ErrorCode.SANDBOX_CONFIG_INVALID,
        op=op,
        context={"backend": _BACKEND_ID, "user": str(name)},
    )


def _endpoint(url: str, port: int, exposed_ports: tuple[int, ...]) -> ExposedPortEndpoint:
    parsed = urlparse(url)
    host = parsed.hostname
    if parsed.scheme not in {"http", "https"} or not host:
        raise ExposedPortUnavailableError(
            port=port,
            exposed_ports=exposed_ports,
            reason="backend_unavailable",
            context={"backend": _BACKEND_ID, "detail": "invalid_port_url"},
        )
    public_port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return ExposedPortEndpoint(host=host, port=public_port, tls=parsed.scheme == "https", query=parsed.query)


def _preferences(options: SandboxPleaseSandboxClientOptions) -> ProviderPreferences | None:
    prefs: dict[str, Any] = {}
    for name in ("order", "only", "ignore", "require", "sort", "region", "allow_fallbacks"):
        value = getattr(options, name)
        if value is not None:
            prefs[name] = value
    if options.exposed_ports:
        require = prefs.get("require")
        if require is None:
            prefs["require"] = ["ports"]
        elif isinstance(require, list) and "ports" not in require:
            prefs["require"] = [*require, "ports"]
        elif isinstance(require, dict) and "ports" not in require:
            prefs["require"] = {**require, "ports": True}
    return cast(ProviderPreferences, prefs) if prefs else None


def _reject_unsupported_manifest(manifest: Manifest) -> None:
    for path, entry in manifest.entries.items():
        if isinstance(entry, Mount):
            raise ValueError(
                f"SandboxPleaseSandboxClient does not support mount {path}. Remove it before creating a session."
            )
    if manifest.users or manifest.groups:
        raise ValueError("SandboxPleaseSandboxClient does not support manifest users or groups.")
    for grant in manifest.extra_path_grants:
        if grant.host_path is not None:
            raise ValueError(
                f"SandboxPleaseSandboxClient does not support host path grants. Remove the grant for {grant.path}."
            )


def _coerce_options(options: object) -> SandboxPleaseSandboxClientOptions:
    if options is None:
        return SandboxPleaseSandboxClientOptions()
    if isinstance(options, SandboxPleaseSandboxClientOptions):
        return options
    if isinstance(options, Mapping):
        try:
            mapped = cast(Mapping[str, object], options)
            return SandboxPleaseSandboxClientOptions.model_validate(dict(mapped))
        except ValidationError:
            raise
    raise TypeError(
        "SandboxPleaseSandboxClient requires SandboxPleaseSandboxClientOptions. "
        "Dictionary options are parsed only when they match that model."
    )


class SandboxPleaseSandboxClient(BaseSandboxClient[SandboxPleaseSandboxClientOptions]):
    """SandboxPlease client for ``SandboxRunConfig(client=...)``.

    ``SandboxPleaseSandboxClient()`` reads ``SANDBOXPLEASE_API_KEY`` the same way ``SandboxPlease()`` does.
    Pass an ``AsyncSandboxPlease`` to reuse a client you already opened.
    """

    backend_id = _BACKEND_ID
    supports_default_options = True

    def __init__(
        self,
        api: AsyncSandboxPlease | None = None,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        super().__init__()
        self._api = api if api is not None else AsyncSandboxPlease(api_key, base_url=base_url, timeout=timeout)
        self._instrumentation = Instrumentation()

    async def create(
        self,
        *,
        snapshot: SnapshotSpec | SnapshotBase | None = None,
        manifest: Manifest | None = None,
        options: SandboxPleaseSandboxClientOptions | None = None,
    ) -> SandboxSession:
        # Options are validated before any sandbox exists, including unknown fields.
        resolved = _coerce_options(options)
        workspace = manifest if manifest is not None else Manifest()
        _reject_unsupported_manifest(workspace)
        workspace = self._validate_manifest_for_create(workspace)
        sandbox = await self._open(resolved)
        session_id = uuid.uuid4()
        state = SandboxPleaseSandboxSessionState(
            session_id=session_id,
            manifest=workspace,
            snapshot=resolve_snapshot(snapshot, str(session_id)),
            exposed_ports=resolved.exposed_ports,
            sandbox_id=sandbox.id,
            sandbox=resolved.provider or "auto",
            size=resolved.size,
            timeout=resolved.timeout,
            idle_timeout=resolved.idle_timeout,
            template=resolved.template,
            network=resolved.network,
            provider_preferences=cast(dict[str, Any] | None, _preferences(resolved)),
        )
        try:
            inner = _Session(state=state, api=self._api, sandbox=sandbox)
        except Exception:
            await sandbox.kill()
            raise
        return self._wrap_session(inner, instrumentation=self._instrumentation)

    async def delete(self, session: SandboxSession) -> SandboxSession:
        inner = session._inner  # pyright: ignore[reportPrivateUsage]
        if not isinstance(inner, _Session):
            raise TypeError("SandboxPleaseSandboxClient.delete expects a session it created")
        await inner.release()
        return session

    async def resume(self, state: SandboxSessionState) -> SandboxSession:
        if not isinstance(state, SandboxPleaseSandboxSessionState):
            raise TypeError("SandboxPleaseSandboxClient.resume expects SandboxPleaseSandboxSessionState")
        state.assert_path_grants_rebound()
        sandbox, preserved = await self._reattach(state)
        if sandbox.id != state.sandbox_id:
            state = state.model_copy(update={"sandbox_id": sandbox.id})
        inner = _Session(state=state, api=self._api, sandbox=sandbox)
        inner.mark_preserved(preserved)
        return self._wrap_session(inner, instrumentation=self._instrumentation)

    def deserialize_session_state(self, payload: dict[str, object]) -> SandboxSessionState:
        return self._deserialize_session_state_payload(payload, SandboxPleaseSandboxSessionState)

    async def _open(self, options: SandboxPleaseSandboxClientOptions) -> AsyncSandbox:
        created = await self._api.sandboxes.create(
            options.provider or "auto",
            size=cast(str | CustomSize | None, options.size),
            provider=_preferences(options),
            timeout=options.timeout,
            idle_timeout=options.idle_timeout,
            template=options.template,
            network=cast(NetworkPolicy | None, options.network),
        )
        if isinstance(created, list):  # pragma: no cover - count is never set
            raise RuntimeError("SandboxPleaseSandboxClient creates one sandbox")
        return created

    async def _reattach(self, state: SandboxPleaseSandboxSessionState) -> tuple[AsyncSandbox, bool]:
        try:
            current = await self._api.sandboxes.get(state.sandbox_id)
        except NotFoundError:
            current = None
        if current is not None and current.status == "paused":
            await current.resume()
            return current, True
        if current is not None and current.status == "running":
            return current, True
        replacement = await self._api.sandboxes.create(
            state.sandbox,
            size=cast(str | CustomSize | None, state.size),
            provider=cast(ProviderPreferences | None, state.provider_preferences),
            timeout=state.timeout,
            idle_timeout=state.idle_timeout,
            template=state.template,
            network=cast(NetworkPolicy | None, state.network),
        )
        if isinstance(replacement, list):  # pragma: no cover - count is never set
            raise RuntimeError("SandboxPleaseSandboxClient creates one sandbox")
        return replacement, False
