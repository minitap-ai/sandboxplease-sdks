import type { Attempt, Skipped } from "./types.js";

/** Fields every SandboxPlease API error carries, as sent in the `{ error: { ... } }` body. */
export interface ErrorFields {
  /** What went wrong and how to fix it. */
  hint?: string;
  /** Docs page for this error code. */
  docsURL?: string;
  /** Id of the failed request: quote it when you contact support. */
  requestId?: string;
  details?: unknown;
}

/**
 * Base class of every error the SDK throws. `code` is stable and safe to branch on;
 * the message already includes the hint and the docs link.
 */
export class SandboxPleaseError extends Error {
  override name = "SandboxPleaseError";
  /** HTTP status, or 0 when the error happened before any response. */
  declare readonly status: number;
  declare readonly code: string;
  declare readonly hint?: string;
  declare readonly docsURL?: string;
  declare readonly requestId?: string;
  declare readonly details?: unknown;

  constructor(status: number, code: string, message: string, fields: ErrorFields = {}) {
    super(formatMessage(code, message, fields));
    hide(this, { status, code, ...fields });
  }
}

// Non-enumerable, so an uncaught error prints its message and stack, not a dump of its fields.
function hide(target: object, fields: Record<string, unknown>): void {
  for (const [key, value] of Object.entries(fields)) Object.defineProperty(target, key, { value });
}

/**
 * Settles `promise`, re-capturing a SandboxPleaseError's stack from the caller's frames, so an uncaught error points at
 * the line that called the SDK instead of SDK internals. Public methods must return it without awaiting first.
 */
export async function surface<T>(promise: Promise<T>): Promise<T> {
  try {
    return await promise;
  } catch (error) {
    if (!(error instanceof SandboxPleaseError)) throw error;
    // A fresh macrotask leaves no runtime frame (processTicksAndRejections) under the caller's async frames.
    await new Promise((resolve) => setTimeout(resolve, 0));
    Error.captureStackTrace?.(error, surface);
    throw error;
  }
}

function formatMessage(code: string, message: string, fields: ErrorFields): string {
  const lines = [`[${code}] ${message}`];
  if (fields.hint) lines.push(`  hint: ${fields.hint}`);
  if (fields.docsURL) lines.push(`  docs: ${fields.docsURL}`);
  if (fields.requestId) lines.push(`  request: ${fields.requestId}`);
  return lines.join("\n");
}

export class InvalidRequestError extends SandboxPleaseError {
  override name = "InvalidRequestError";
}

export class AuthenticationError extends SandboxPleaseError {
  override name = "AuthenticationError";
}

export class InsufficientCreditsError extends SandboxPleaseError {
  override name = "InsufficientCreditsError";
  /** Account balance in USD when the request was refused. */
  get balance(): number | undefined {
    return (this.details as { balance?: number } | undefined)?.balance;
  }
}

export class NoEligibleProviderError extends SandboxPleaseError {
  override name = "NoEligibleProviderError";
  /** Every provider that was considered, with the reason it was left out. */
  get skipped(): Skipped[] {
    return (this.details as { skipped?: Skipped[] } | undefined)?.skipped ?? [];
  }
}

export class NotFoundError extends SandboxPleaseError {
  override name = "NotFoundError";
}

export class SandboxEndedError extends SandboxPleaseError {
  override name = "SandboxEndedError";
}

/** The sandbox is paused: `resume()` it, then retry. */
export class SandboxPausedError extends SandboxPleaseError {
  override name = "SandboxPausedError";
}

/** The account may not do this: a new account's limits (`new_account_limit`), a suspended account, or an invite still pending. `code` says which. */
export class PermissionDeniedError extends SandboxPleaseError {
  override name = "PermissionDeniedError";
}

/**
 * The free try (no card) does not cover this call (`upgrade_required`): a bigger size, another provider, GPUs, devices,
 * snapshots, pause, or the 5 free minutes are used up. A card at `upgradeUrl` unlocks everything.
 */
export class UpgradeRequiredError extends InsufficientCreditsError {
  override name = "UpgradeRequiredError";
  /** Where a human adds a card to unlock every provider, size and feature. */
  get upgradeUrl(): string | undefined {
    return (this.details as { upgrade_url?: string } | undefined)?.upgrade_url;
  }
  /** Seconds left on the free try. */
  get freeSecondsLeft(): number | undefined {
    return (this.details as { free_seconds_left?: number } | undefined)?.free_seconds_left;
  }
  /** What the refused call asked for, e.g. `"large"` for a size. */
  get asked(): unknown {
    return (this.details as { asked?: unknown } | undefined)?.asked;
  }
}

/** The API key used up its credit limit for the period, or its daily cap (`key_limit_reached`). */
export class KeyLimitError extends InsufficientCreditsError {
  override name = "KeyLimitError";
  /** The limit that refused the call, such as `daily_cap_usd`; undefined for the key's credit limit. */
  get rule(): string | undefined {
    return (this.details as { rule?: string } | undefined)?.rule;
  }
}

/** The feature is in private beta and not open to this account yet, e.g. mobile devices. Your interest is recorded. */
export class FeatureNotLiveError extends SandboxPleaseError {
  override name = "FeatureNotLiveError";
  /** The gated feature, e.g. `"mobile_devices"`. */
  get feature(): string | undefined {
    return (this.details as { feature?: string } | undefined)?.feature;
  }
  /** The device kinds asked for that are coming soon, e.g. `["android_tv"]`; empty when the whole feature is gated. */
  get comingSoon(): string[] {
    return (this.details as { coming_soon?: string[] } | undefined)?.coming_soon ?? [];
  }
}

export class RateLimitError extends SandboxPleaseError {
  override name = "RateLimitError";
  /** Seconds to wait before retrying, when the API says. */
  get retryAfter(): number | undefined {
    return (this.details as { retry_after_s?: number } | undefined)?.retry_after_s;
  }
  /** The key policy rule that refused the call (`max_running`, `daily_cap_usd`…), when a key policy did. */
  get rule(): string | undefined {
    return (this.details as { rule?: string } | undefined)?.rule;
  }
}

/** The workspace already has its limit of mobile devices attached (10). Pause or kill a sandbox to free some, or contact support for more. */
export class DeviceLimitError extends RateLimitError {
  override name = "DeviceLimitError";
  get limit(): number | undefined {
    return (this.details as { limit?: number } | undefined)?.limit;
  }
  /** Devices attached across the workspace's running sandboxes and the creates in flight. */
  get inUse(): number | undefined {
    return (this.details as { in_use?: number } | undefined)?.in_use;
  }
  get requested(): number | undefined {
    return (this.details as { requested?: number } | undefined)?.requested;
  }
}

/** The API key's policy refused the call (provider, region, operation, IP…), or the key is disabled. */
export class KeyPolicyError extends SandboxPleaseError {
  override name = "KeyPolicyError";
  /** The policy rule that refused the call, such as `allowed_regions` or `ip_allowlist`. */
  get rule(): string | undefined {
    return (this.details as { rule?: string } | undefined)?.rule;
  }
}

export class ProviderError extends SandboxPleaseError {
  override name = "ProviderError";
  /** Each provider tried, in order, with its error. */
  get attempts(): Attempt[] {
    return (this.details as { attempts?: Attempt[] } | undefined)?.attempts ?? [];
  }
  get skipped(): Skipped[] {
    return (this.details as { skipped?: Skipped[] } | undefined)?.skipped ?? [];
  }
}

/** The request did not complete: network failure or client-side timeout. */
export class ConnectionError extends SandboxPleaseError {
  override name = "ConnectionError";
}

/** Thrown by `sandbox.exec(cmd, { check: true })` when the command exits non-zero. */
export class CommandError extends SandboxPleaseError {
  override name = "CommandError";
  declare readonly cmd: string;
  declare readonly exitCode: number;
  declare readonly stdout: string;
  declare readonly stderr: string;

  constructor(cmd: string, exitCode: number, stdout: string, stderr: string) {
    const tail = stderr.trim().split("\n").slice(-5).join("\n    ");
    super(0, "command_failed", `\`${cmd}\` exited with code ${exitCode}`, {
      hint: tail ? `stderr:\n    ${tail}` : "the command wrote nothing to stderr",
    });
    hide(this, { cmd, exitCode, stdout, stderr });
  }
}

const byCode: Record<string, typeof SandboxPleaseError> = {
  device_limit_reached: DeviceLimitError,
  feature_not_live: FeatureNotLiveError,
  feature_not_supported: InvalidRequestError,
  insufficient_credits: InsufficientCreditsError,
  key_limit_reached: KeyLimitError,
  key_disabled: KeyPolicyError,
  no_eligible_provider: NoEligibleProviderError,
  policy_violation: KeyPolicyError,
  provider_error: ProviderError,
  provider_unavailable: ProviderError,
  sandbox_ended: SandboxEndedError,
  sandbox_paused: SandboxPausedError,
  snapshot_expired: NotFoundError,
  too_many_sandboxes: RateLimitError,
  upgrade_required: UpgradeRequiredError,
};

const byStatus: Record<number, typeof SandboxPleaseError> = {
  400: InvalidRequestError,
  401: AuthenticationError,
  402: InsufficientCreditsError,
  403: PermissionDeniedError,
  404: NotFoundError,
  429: RateLimitError,
  502: ProviderError,
};

type ErrorBody = {
  error?: {
    code?: string;
    message?: string;
    hint?: string;
    docs_url?: string;
    request_id?: string;
    details?: unknown;
    upgrade_url?: string;
    free_seconds_left?: number;
  };
};

/** An `{ type: "error" }` event of an exec stream, which carries the same fields as an error body. */
export function errorFromStreamEvent(
  event: { code?: string; message?: string; hint?: string; request_id?: string },
  requestId?: string,
): SandboxPleaseError {
  const status = event.code === "internal" ? 500 : 502;
  return errorFromResponse(status, { error: { code: "provider_error", message: "exec failed", ...event } }, requestId);
}

export function errorFromResponse(status: number, body: unknown, requestId?: string): SandboxPleaseError {
  const error = (body as ErrorBody | null)?.error;
  const code = error?.code ?? "http_error";
  const Class = byCode[code] ?? byStatus[status] ?? SandboxPleaseError;
  return new Class(status, code, error?.message ?? `HTTP ${status}`, {
    hint: error?.hint,
    docsURL: error?.docs_url,
    requestId: error?.request_id ?? requestId,
    details: withUpgrade(error),
  });
}

// upgrade_required carries its fields beside details; they join details so the error's getters read one place.
function withUpgrade(error: NonNullable<ErrorBody["error"]> | undefined): unknown {
  if (error?.upgrade_url === undefined && error?.free_seconds_left === undefined) return error?.details;
  return {
    ...(error.details as object | undefined),
    upgrade_url: error.upgrade_url,
    free_seconds_left: error.free_seconds_left,
  };
}
