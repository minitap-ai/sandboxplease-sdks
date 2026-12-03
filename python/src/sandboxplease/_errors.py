from __future__ import annotations

import functools
from collections.abc import Awaitable, Callable
from typing import Any, ParamSpec, TypeVar, cast

P = ParamSpec("P")
T = TypeVar("T")


def surface(fn: Callable[P, T]) -> Callable[P, T]:
    """Drops SDK frames from a SandboxPleaseError's traceback, so an uncaught error ends at the caller's line."""

    @functools.wraps(fn)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return fn(*args, **kwargs)
        except SandboxPleaseError as error:
            raise error.with_traceback(None) from error.__cause__

    return wrapper


def surface_async(fn: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return await fn(*args, **kwargs)
        except SandboxPleaseError as error:
            raise error.with_traceback(None) from error.__cause__

    return wrapper


class SandboxPleaseError(Exception):
    """Base class of every error the SDK raises.

    ``code`` is stable and safe to branch on. ``str(error)`` already includes the hint,
    the docs link and the request id to quote to support.
    """

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        hint: str | None = None,
        docs_url: str | None = None,
        request_id: str | None = None,
        details: Any = None,
    ) -> None:
        self.status = status
        """HTTP status, or 0 when the error happened before any response."""
        self.code = code
        self.message = message
        self.hint = hint
        self.docs_url = docs_url
        self.request_id = request_id
        self.details = details
        super().__init__(self._format())

    def _format(self) -> str:
        lines = [f"[{self.code}] {self.message}"]
        if self.hint:
            lines.append(f"  hint: {self.hint}")
        if self.docs_url:
            lines.append(f"  docs: {self.docs_url}")
        if self.request_id:
            lines.append(f"  request: {self.request_id}")
        return "\n".join(lines)

    def _detail(self, key: str, default: Any = None) -> Any:
        details: Any = self.details
        return cast(dict[str, Any], details).get(key, default) if isinstance(details, dict) else default


class InvalidRequestError(SandboxPleaseError):
    pass


class AuthenticationError(SandboxPleaseError):
    pass


class InsufficientCreditsError(SandboxPleaseError):
    @property
    def balance(self) -> float | None:
        """Account balance in USD when the request was refused."""
        return self._detail("balance")


class UpgradeRequiredError(InsufficientCreditsError):
    """The free try (no card) does not cover this call (``upgrade_required``): a bigger size, another provider, GPUs,
    devices, snapshots, pause, or the 5 free minutes are used up. A card at ``upgrade_url`` unlocks everything."""

    @property
    def upgrade_url(self) -> str | None:
        """Where a human adds a card to unlock every provider, size and feature."""
        return self._detail("upgrade_url")

    @property
    def free_seconds_left(self) -> int | None:
        """Seconds left on the free try."""
        return self._detail("free_seconds_left")

    @property
    def asked(self) -> Any:
        """What the refused call asked for, e.g. ``"large"`` for a size."""
        return self._detail("asked")


class NoEligibleProviderError(SandboxPleaseError):
    @property
    def skipped(self) -> list[dict[str, str]]:
        """Every provider that was considered, with the reason it was left out."""
        return self._detail("skipped", [])


class NotFoundError(SandboxPleaseError):
    pass


class SandboxEndedError(SandboxPleaseError):
    pass


class SandboxPausedError(SandboxPleaseError):
    """The sandbox is paused: ``resume()`` it, then retry."""


class PermissionDeniedError(SandboxPleaseError):
    """The account may not do this: a new account's limits (``new_account_limit``), a suspended account, or an
    invite still pending. ``code`` says which."""


class FeatureNotLiveError(SandboxPleaseError):
    """The feature, e.g. mobile devices, is in private beta and not open to this account yet. Interest is recorded."""

    @property
    def feature(self) -> str | None:
        """The gated feature, e.g. ``"mobile_devices"``."""
        return self._detail("feature")

    @property
    def coming_soon(self) -> list[str]:
        """The device kinds asked for that are coming soon, e.g. ``["android_tv"]``; empty when the feature is gated."""
        return self._detail("coming_soon", [])


class RateLimitError(SandboxPleaseError):
    @property
    def retry_after(self) -> float | None:
        """Seconds to wait before retrying, when the API says."""
        return self._detail("retry_after_s")

    @property
    def rule(self) -> str | None:
        """The key policy rule that refused the call (``max_running``, ``daily_cap_usd``...), when a key policy did."""
        return self._detail("rule")


class DeviceLimitError(RateLimitError):
    """The workspace already has its limit of mobile devices attached (10). Pause or kill a sandbox to free some, or
    contact support for more."""

    @property
    def limit(self) -> int | None:
        return self._detail("limit")

    @property
    def in_use(self) -> int | None:
        """Devices attached across the workspace's running sandboxes and the creates in flight."""
        return self._detail("in_use")

    @property
    def requested(self) -> int | None:
        return self._detail("requested")


class KeyPolicyError(SandboxPleaseError):
    """The API key's policy refused the call (provider, region, operation, IP...), or the key is disabled."""

    @property
    def rule(self) -> str | None:
        """The policy rule that refused the call, such as ``allowed_regions`` or ``ip_allowlist``."""
        return self._detail("rule")


class KeyLimitError(InsufficientCreditsError):
    """The API key used up its credit limit for the period, or its daily cap (``key_limit_reached``)."""

    @property
    def rule(self) -> str | None:
        """The limit that refused the call, such as ``daily_cap_usd``; ``None`` for the key's credit limit."""
        return self._detail("rule")


class ProviderError(SandboxPleaseError):
    @property
    def attempts(self) -> list[dict[str, Any]]:
        """Each provider tried, in order, with its error."""
        return self._detail("attempts", [])

    @property
    def skipped(self) -> list[dict[str, str]]:
        return self._detail("skipped", [])


class APIConnectionError(SandboxPleaseError):
    """The request did not complete: network failure or client-side timeout."""


class CommandError(SandboxPleaseError):
    """Raised by ``sandbox.exec(cmd, check=True)`` when the command exits non-zero."""

    def __init__(self, cmd: str, exit_code: int, stdout: str, stderr: str) -> None:
        self.cmd = cmd
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr
        tail = "\n    ".join(stderr.strip().splitlines()[-5:])
        super().__init__(
            0,
            "command_failed",
            f"`{cmd}` exited with code {exit_code}",
            hint=f"stderr:\n    {tail}" if tail else "the command wrote nothing to stderr",
        )


_BY_CODE: dict[str, type[SandboxPleaseError]] = {
    "device_limit_reached": DeviceLimitError,
    "feature_not_live": FeatureNotLiveError,
    "feature_not_supported": InvalidRequestError,
    "insufficient_credits": InsufficientCreditsError,
    "key_limit_reached": KeyLimitError,
    "key_disabled": KeyPolicyError,
    "no_eligible_provider": NoEligibleProviderError,
    "policy_violation": KeyPolicyError,
    "provider_error": ProviderError,
    "provider_unavailable": ProviderError,
    "sandbox_ended": SandboxEndedError,
    "sandbox_paused": SandboxPausedError,
    "snapshot_expired": NotFoundError,
    "too_many_sandboxes": RateLimitError,
    "upgrade_required": UpgradeRequiredError,
}

_BY_STATUS: dict[int, type[SandboxPleaseError]] = {
    400: InvalidRequestError,
    401: AuthenticationError,
    402: InsufficientCreditsError,
    403: PermissionDeniedError,
    404: NotFoundError,
    429: RateLimitError,
    502: ProviderError,
}


def error_from_response(status: int, body: Any, request_id: str | None = None) -> SandboxPleaseError:
    error: dict[str, Any] = (cast(dict[str, Any], body).get("error") or {}) if isinstance(body, dict) else {}
    code: str = error.get("code") or "http_error"
    cls = _BY_CODE.get(code) or _BY_STATUS.get(status) or SandboxPleaseError
    return cls(
        status,
        code,
        error.get("message") or f"HTTP {status}",
        hint=error.get("hint"),
        docs_url=error.get("docs_url"),
        request_id=error.get("request_id") or request_id,
        details=_with_upgrade(error),
    )


def error_from_stream_event(event: dict[str, Any], request_id: str | None = None) -> SandboxPleaseError:
    """An ``{"type": "error"}`` event of an exec stream, which carries the same fields as an error body."""
    status = 500 if event.get("code") == "internal" else 502
    return error_from_response(
        status, {"error": {"code": "provider_error", "message": "exec failed", **event}}, request_id
    )


# upgrade_required carries its fields beside details; they join details so the error's properties read one place.
def _with_upgrade(error: dict[str, Any]) -> Any:
    if "upgrade_url" not in error and "free_seconds_left" not in error:
        return error.get("details")
    details: dict[str, Any] = error.get("details") or {}
    return {
        **details,
        "upgrade_url": error.get("upgrade_url"),
        "free_seconds_left": error.get("free_seconds_left"),
    }
