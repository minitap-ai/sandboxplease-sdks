import { describe, expect, it } from "vitest";
import { errorFromResponse, errorFromStreamEvent } from "../src/errors.js";
import {
  AuthenticationError,
  InsufficientCreditsError,
  KeyLimitError,
  KeyPolicyError,
  NoEligibleProviderError,
  PermissionDeniedError,
  ProviderError,
  RateLimitError,
  SandboxEndedError,
  SandboxPausedError,
  SandboxPleaseError,
  UpgradeRequiredError,
} from "../src/index.js";

describe("errorFromResponse", () => {
  it("calls a sandbox ended only when the API says so, not for every 409", () => {
    const booting = errorFromResponse(409, {
      error: { code: "device_booting", message: "The device is still booting" },
    });
    expect(booting).not.toBeInstanceOf(SandboxEndedError);
    expect(booting.code).toBe("device_booting");
    expect(errorFromResponse(409, { error: { code: "sandbox_ended", message: "x" } })).toBeInstanceOf(
      SandboxEndedError,
    );
  });

  it("says how long to wait on a rate limit", () => {
    const limited = errorFromResponse(429, {
      error: { code: "rate_limited", message: "x", details: { retry_after_s: 12 } },
    });
    expect((limited as RateLimitError).retryAfter).toBe(12);
  });

  it("builds an exec stream error from the event's code, hint and request id", () => {
    const broke = errorFromStreamEvent({
      code: "internal",
      message: "The command stream broke on our side",
      hint: "Run the command again",
      request_id: "req_1",
    });
    expect(broke).not.toBeInstanceOf(ProviderError);
    expect(broke.status).toBe(500);
    expect(broke.hint).toBe("Run the command again");
    expect(broke.requestId).toBe("req_1");
    expect(errorFromStreamEvent({ message: "e2b: boom" })).toBeInstanceOf(ProviderError);
  });

  it("maps API error codes to typed errors carrying their details", () => {
    const noProvider = errorFromResponse(400, {
      error: {
        code: "no_eligible_provider",
        message: "No provider matches this request",
        details: { skipped: [{ provider: "e2b", reason: "ignored" }] },
      },
    });
    expect(noProvider).toBeInstanceOf(NoEligibleProviderError);
    expect((noProvider as NoEligibleProviderError).skipped).toEqual([{ provider: "e2b", reason: "ignored" }]);

    const broke = errorFromResponse(402, {
      error: { code: "insufficient_credits", message: "x", details: { balance: 0.2 } },
    });
    expect(broke).toBeInstanceOf(InsufficientCreditsError);
    expect((broke as InsufficientCreditsError).balance).toBe(0.2);

    const free = errorFromResponse(402, {
      error: {
        code: "upgrade_required",
        message: "The free try runs the smallest size only",
        upgrade_url: "https://sandboxplease.com/settings/credits",
        free_seconds_left: 240,
        details: { balance: 0, asked: "large" },
      },
    }) as UpgradeRequiredError;
    expect(free).toBeInstanceOf(UpgradeRequiredError);
    expect(free).toBeInstanceOf(InsufficientCreditsError);
    expect([free.upgradeUrl, free.freeSecondsLeft, free.asked, free.balance]).toEqual([
      "https://sandboxplease.com/settings/credits",
      240,
      "large",
      0,
    ]);

    const failed = errorFromResponse(502, {
      error: { code: "provider_error", message: "e2b: boom", details: { attempts: [{ provider: "e2b", ok: false }] } },
    });
    expect(failed).toBeInstanceOf(ProviderError);
    expect((failed as ProviderError).attempts).toHaveLength(1);
  });

  it("names the key policy rule that refused the call", () => {
    const refused = errorFromResponse(403, {
      error: { code: "policy_violation", message: "x", details: { rule: "allowed_regions" } },
    });
    expect(refused).toBeInstanceOf(KeyPolicyError);
    expect((refused as KeyPolicyError).rule).toBe("allowed_regions");
    expect(errorFromResponse(403, { error: { code: "key_disabled", message: "x" } })).toBeInstanceOf(KeyPolicyError);

    const capped = errorFromResponse(429, {
      error: { code: "policy_limit_reached", message: "x", details: { rule: "max_running" } },
    });
    expect(capped).toBeInstanceOf(RateLimitError);
    expect((capped as RateLimitError).rule).toBe("max_running");
  });

  it("tells a key limit, a paused sandbox and an account limit apart", () => {
    const capped = errorFromResponse(402, {
      error: { code: "key_limit_reached", message: "x", details: { rule: "daily_cap_usd" } },
    });
    expect(capped).toBeInstanceOf(KeyLimitError);
    expect(capped).toBeInstanceOf(InsufficientCreditsError);
    expect((capped as KeyLimitError).rule).toBe("daily_cap_usd");
    expect(errorFromResponse(409, { error: { code: "sandbox_paused", message: "x" } })).toBeInstanceOf(
      SandboxPausedError,
    );
    const young = errorFromResponse(403, { error: { code: "new_account_limit", message: "x" } });
    expect(young).toBeInstanceOf(PermissionDeniedError);
    expect(young.code).toBe("new_account_limit");
  });

  it("falls back to the HTTP status when the body is not an API error", () => {
    const err = errorFromResponse(401, null);
    expect(err).toBeInstanceOf(AuthenticationError);
    expect(err).toMatchObject({ status: 401, code: "http_error", message: "[http_error] HTTP 401" });
    expect(errorFromResponse(500, "oops")).toBeInstanceOf(SandboxPleaseError);
  });

  it("keeps the hint, docs link and request id, and falls back to the x-request-id header", () => {
    const body = {
      error: { code: "invalid_key", message: "Key revoked", hint: "Create a new key", docs_url: "https://d" },
    };
    const err = errorFromResponse(401, body, "req_header");
    expect(err).toMatchObject({ hint: "Create a new key", docsURL: "https://d", requestId: "req_header" });
    expect(err.message).toBe(
      "[invalid_key] Key revoked\n  hint: Create a new key\n  docs: https://d\n  request: req_header",
    );
  });
});
