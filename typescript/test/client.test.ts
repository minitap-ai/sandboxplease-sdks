import { readFile } from "node:fs/promises";
import { inspect } from "node:util";
import { afterEach, describe, expect, it, vi } from "vitest";
import { backoffDelay } from "../src/http.js";
import {
  AuthenticationError,
  ConnectionError,
  DeviceLimitError,
  FeatureNotLiveError,
  InvalidRequestError,
  NoEligibleProviderError,
  NotFoundError,
  RateLimitError,
  SandboxPlease,
  VERSION,
} from "../src/index.js";

const sandbox = { id: "sbx_1", provider: "fake", status: "running" };

function fakeFetch(...responses: (() => Response)[]) {
  const calls: { url: string; init: RequestInit }[] = [];
  const fetch = (async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    const next = responses[Math.min(calls.length, responses.length) - 1];
    return next!();
  }) as unknown as typeof globalThis.fetch;
  return { fetch, calls };
}

const json =
  (status: number, body: unknown, headers: Record<string, string> = {}) =>
  () =>
    new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });

const client = (fetch: typeof globalThis.fetch, maxRetries = 2) =>
  new SandboxPlease({ apiKey: "sp-test", baseURL: "http://api.test", fetch, maxRetries });

afterEach(() => {
  vi.unstubAllEnvs();
  vi.useRealTimers();
});

describe("logging the client", () => {
  it("never prints the API key", async () => {
    const { fetch } = fakeFetch(json(201, sandbox));
    const sp = new SandboxPlease({ apiKey: "sp-v1-do-not-print", fetch });
    const sbx = await sp.sandboxes.create();
    expect(inspect(sp, { depth: Infinity })).not.toContain("sp-v1-do-not-print");
    expect(inspect(sbx, { depth: Infinity })).not.toContain("sp-v1-do-not-print");
    expect(JSON.stringify(sp)).not.toContain("sp-v1-do-not-print");
  });
});

describe("fallback", () => {
  it("says which provider the router left and why", async () => {
    const fellBack = { ...sandbox, provider: "upstash", fallback: { from: "e2b", reason: "plan_limit" } };
    const { fetch } = fakeFetch(json(201, fellBack), json(201, { ...sandbox, fallback: null }));
    const sp = client(fetch);
    expect((await sp.sandboxes.create({ provider: { order: ["e2b", "upstash"] } })).fallback).toEqual({
      from: "e2b",
      reason: "plan_limit",
    });
    expect((await sp.sandboxes.create()).fallback).toBeNull();
  });

  it("reads an older API's boolean as no detail", async () => {
    const { fetch } = fakeFetch(json(201, { ...sandbox, fallback: true }));
    expect((await client(fetch).sandboxes.create()).fallback).toBeNull();
  });
});

describe("retries", () => {
  it("retries create on 503 with the same idempotency key, then returns the sandbox", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, advanceTimeDelta: 1000 });
    const { fetch, calls } = fakeFetch(json(503, {}), json(201, sandbox));
    const sbx = await client(fetch).sandboxes.create();
    expect(sbx.id).toBe("sbx_1");
    expect(calls).toHaveLength(2);
    const keys = calls.map((c) => (c.init.headers as Record<string, string>)["idempotency-key"]);
    expect(keys[0]).toMatch(/^[0-9a-f-]{36}$/);
    expect(keys[1]).toBe(keys[0]);
  });

  it("kills every sandbox in reach in one call, retried on 503 since killing twice is safe", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, advanceTimeDelta: 1000 });
    const result = { killed: 2, pending: 1, killed_ids: ["sbx_1", "sbx_2"], pending_ids: ["sbx_3"] };
    const { fetch, calls } = fakeFetch(json(503, {}), json(200, result));
    expect(await client(fetch).sandboxes.killAll({ provider: "e2b" })).toEqual(result);
    expect(calls.map((c) => [c.url, c.init.method, c.init.body])).toEqual([
      ["http://api.test/v1/sandboxes/kill-all", "POST", '{"provider":"e2b"}'],
      ["http://api.test/v1/sandboxes/kill-all", "POST", '{"provider":"e2b"}'],
    ]);
  });

  it("sends idleTimeout and olderThanHours under their API names and reads the key", async () => {
    const key = { name: "ci", balance_usd: 24.5, credit_limit_usd: null, limit_remaining_usd: null };
    const { fetch, calls } = fakeFetch(
      json(201, { ...sandbox, idle_timeout: 300 }),
      json(200, { killed: 0, pending: 0, killed_ids: [], pending_ids: [] }),
      json(200, key),
    );
    const sp = client(fetch);
    expect((await sp.sandboxes.create({ idleTimeout: 300 })).idleTimeout).toBe(300);
    await sp.sandboxes.killAll({ olderThanHours: 6 });
    expect(await sp.key()).toEqual(key);
    expect(calls.map((c) => [c.url, c.init.body ?? null])).toEqual([
      ["http://api.test/v1/sandboxes", '{"idle_timeout":300}'],
      ["http://api.test/v1/sandboxes/kill-all", '{"older_than_hours":6}'],
      ["http://api.test/v1/key", null],
    ]);
  });

  it("does not retry exec, which is not idempotent", async () => {
    const { fetch, calls } = fakeFetch(json(201, sandbox), json(503, {}));
    const sbx = await client(fetch).sandboxes.create();
    await expect(sbx.exec("echo hi")).rejects.toMatchObject({ status: 503 });
    expect(calls).toHaveLength(2);
  });

  it("gives up after maxRetries and throws the typed error with its hint", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, advanceTimeDelta: 1000 });
    const limited = json(
      429,
      { error: { code: "too_many_sandboxes", message: "20 running", hint: "Kill one", docs_url: "https://d/x" } },
      { "retry-after": "0" },
    );
    const { fetch, calls } = fakeFetch(limited);
    const err = await client(fetch, 1)
      .sandboxes.list()
      .catch((e: unknown) => e);
    expect(calls).toHaveLength(2);
    expect(err).toBeInstanceOf(RateLimitError);
    expect((err as RateLimitError).message).toBe(
      "[too_many_sandboxes] 20 running\n  hint: Kill one\n  docs: https://d/x",
    );
  });

  it("backs off exponentially with jitter and honours Retry-After", () => {
    for (let attempt = 0; attempt < 6; attempt++) {
      const cap = Math.min(500 * 2 ** attempt, 8000);
      const delay = backoffDelay(attempt, null);
      expect(delay).toBeGreaterThanOrEqual(cap / 2);
      expect(delay).toBeLessThanOrEqual(cap);
    }
    expect(backoffDelay(0, "3")).toBe(3000);
    expect(backoffDelay(0, "600")).toBe(30_000);
  });
});

describe("configuration", () => {
  it("reads the key and base URL from the environment", async () => {
    vi.stubEnv("SANDBOXPLEASE_API_KEY", "sp-from-env");
    vi.stubEnv("SANDBOXPLEASE_BASE_URL", "http://env.test/");
    const { fetch, calls } = fakeFetch(json(200, { providers: [] }));
    await new SandboxPlease({ fetch }).catalog();
    expect(calls[0]!.url).toBe("http://env.test/v1/catalog");
    const headers = calls[0]!.init.headers as Record<string, string>;
    expect(headers.authorization).toBe("Bearer sp-from-env");
    expect(headers["user-agent"]).toBe(`sandboxplease-js/${VERSION}`);
  });

  it("quotes the create body without starting anything, provider options in the API's field name", async () => {
    const quote = { view: "account", candidates: [{ provider: "instabox" }], skipped: [] };
    const { fetch, calls } = fakeFetch(json(200, quote));
    const sp = new SandboxPlease({ apiKey: "k", baseURL: "http://api.test", fetch });
    const got = await sp.quote({ gpu: { type: "A100" }, duration: 3600, providerOptions: { e2b: { metadata: {} } } });
    expect(got).toEqual(quote);
    expect(calls[0]!.url).toBe("http://api.test/v1/quote");
    expect(JSON.parse(calls[0]!.init.body as string)).toEqual({
      gpu: { type: "A100" },
      duration: 3600,
      provider_options: { e2b: { metadata: {} } },
    });
  });

  it("explains how to get a key when none is set", () => {
    vi.stubEnv("SANDBOXPLEASE_API_KEY", "");
    expect(() => new SandboxPlease()).toThrow(AuthenticationError);
    expect(() => new SandboxPlease()).toThrow(/export SANDBOXPLEASE_API_KEY/);
  });

  it("turns a hung request into a timeout error", async () => {
    const hang = ((_: string, init: RequestInit) =>
      new Promise((_, reject) =>
        init.signal!.addEventListener("abort", () => reject(new Error("aborted"))),
      )) as unknown as typeof globalThis.fetch;
    const sp = new SandboxPlease({ apiKey: "k", baseURL: "http://api.test", fetch: hang, timeout: 20, maxRetries: 0 });
    await expect(sp.catalog()).rejects.toMatchObject({ code: "timeout", constructor: ConnectionError });
  });

  describe("request timeouts", () => {
    const hang = ((_: string, init: RequestInit) =>
      new Promise((_, reject) =>
        init.signal!.addEventListener("abort", () => reject(new Error("aborted"))),
      )) as unknown as typeof globalThis.fetch;

    async function timedOutAfter(call: Promise<unknown>): Promise<string> {
      const error = call.catch((e: Error) => e.message);
      await vi.advanceTimersByTimeAsync(130_000);
      return (await error) as string;
    }

    it("waits 120 s for a create and 60 s for other calls by default", async () => {
      vi.useFakeTimers();
      const sp = client(hang, 0);
      expect(await timedOutAfter(sp.sandboxes.create())).toMatch(/within 120000ms/);
      expect(await timedOutAfter(sp.sandboxes.create({ count: 2 }))).toMatch(/within 120000ms/);
      expect(await timedOutAfter(sp.sandboxes.get("sbx_1"))).toMatch(/within 60000ms/);
    });

    it("uses the client timeout for a create when one is set", async () => {
      vi.useFakeTimers();
      const sp = new SandboxPlease({
        apiKey: "k",
        baseURL: "http://api.test",
        fetch: hang,
        timeout: 30_000,
        maxRetries: 0,
      });
      expect(await timedOutAfter(sp.sandboxes.create())).toMatch(/within 30000ms/);
      expect(await timedOutAfter(sp.sandboxes.get("sbx_1"))).toMatch(/within 30000ms/);
    });
  });
});

describe("sandbox", () => {
  it("exposes where it landed and what it costs", async () => {
    const info = {
      ...sandbox,
      region: "eu",
      size: { name: "standard", cpu: 2, memory_gb: 4 },
      price_per_hour: 0.1488,
      cold_start_ms: 412,
    };
    const sbx = await client(fakeFetch(json(201, info)).fetch).sandboxes.create({ provider: { region: "eu" } });
    expect(sbx).toMatchObject({
      provider: "fake",
      region: "eu",
      size: { name: "standard", cpu: 2, memoryGb: 4 },
      pricePerHour: 0.1488,
      coldStartMs: 412,
    });
  });

  it("points an API error's stack at the calling code, not SDK internals", async () => {
    const refused = json(400, { error: { code: "no_eligible_provider", message: "No provider matches" } });
    const err = (await client(fakeFetch(refused).fetch)
      .sandboxes.create()
      .catch((e: unknown) => e)) as Error;
    const frames = err.stack!.split("\n").filter((l) => l.trimStart().startsWith("at "));
    expect(frames[0]).toContain("client.test.ts");
    expect(err.stack).not.toMatch(/src\/(http|client|errors)\.ts/);
  });
});

describe("provider options", () => {
  it("sends native options verbatim and exposes the provider's own id and metadata", async () => {
    const created = {
      ...sandbox,
      provider: "e2b",
      provider_sandbox_id: "i9xk3l2q8m1n0p7r6s5t",
      provider_metadata: { sandboxID: "i9xk3l2q8m1n0p7r6s5t", domain: "e2b.app" },
    };
    const exited = () =>
      new Response('{"type":"exit","exit_code":0}\n', { headers: { "content-type": "application/x-ndjson" } });
    const { fetch, calls } = fakeFetch(json(201, created), exited);
    const sbx = await client(fetch).sandboxes.create({
      sandbox: "e2b",
      providerOptions: { e2b: { autoPause: true, envVars: { API_TOKEN: "x" } }, modal: { gpu: "T4" } },
    });
    await sbx.exec("apt-get update", { execOptions: { vercel: { sudo: true } } });

    expect(JSON.parse(calls[0]!.init.body as string)).toEqual({
      sandbox: "e2b",
      provider_options: { e2b: { autoPause: true, envVars: { API_TOKEN: "x" } }, modal: { gpu: "T4" } },
    });
    expect(JSON.parse(calls[1]!.init.body as string)).toEqual({
      cmd: "apt-get update",
      exec_options: { vercel: { sudo: true } },
      stream: true,
    });
    expect(sbx.providerSandboxId).toBe("i9xk3l2q8m1n0p7r6s5t");
    expect(sbx.providerMetadata).toEqual({ sandboxID: "i9xk3l2q8m1n0p7r6s5t", domain: "e2b.app" });
  });
});

describe("mobile devices", () => {
  it("asks for devices, exposes the attached ones and names the beta gate", async () => {
    const phone = { id: "dev_1", kind: "android_phone", os_version: "15" };
    const refused = {
      error: {
        code: "feature_not_live",
        message: "x",
        details: { feature: "mobile_devices", coming_soon: ["android_tv"] },
      },
    };
    const { fetch, calls } = fakeFetch(
      json(201, { ...sandbox, devices: [phone], device_price_per_minute: 0.05 }),
      json(409, refused),
    );
    const sp = client(fetch);

    const sbx = await sp.sandboxes.create({ devices: [{ kind: "android_phone", os_version: "15" }] });
    expect(JSON.parse(calls[0]!.init.body as string)).toEqual({
      devices: [{ kind: "android_phone", os_version: "15" }],
    });
    expect(sbx.devices).toEqual([phone]);
    expect(sbx.devicePricePerMinute).toBe(0.05);

    const gated = await sp.sandboxes.create({ devices: [{ kind: "android_tv" }] }).catch((e: unknown) => e);
    expect(gated).toBeInstanceOf(FeatureNotLiveError);
    expect((gated as FeatureNotLiveError).feature).toBe("mobile_devices");
    expect((gated as FeatureNotLiveError).comingSoon).toEqual(["android_tv"]);
  });

  it("names the workspace's device limit when a create passes it", async () => {
    const refused = {
      error: { code: "device_limit_reached", message: "x", details: { limit: 10, in_use: 9, requested: 3 } },
    };
    const sp = client(fakeFetch(json(429, refused)).fetch);

    const err = await sp.sandboxes.create({ devices: [{ kind: "ipad" }] }).catch((e: unknown) => e);

    expect(err).toBeInstanceOf(DeviceLimitError);
    expect(err).toBeInstanceOf(RateLimitError);
    expect(err).toMatchObject({ limit: 10, inUse: 9, requested: 3 });
  });

  const phone = { id: "dev_1", kind: "android_phone", os_version: "15" };
  const booting = json(409, { error: { code: "device_booting", message: "The device is still booting" } });
  const png = () =>
    new Response(new Uint8Array([0x89, 0x50, 0x4e, 0x47]), { headers: { "content-type": "image/png" } });

  it("keeps the attached devices an array", async () => {
    const sbx = await client(fakeFetch(json(201, { ...sandbox, devices: [phone] })).fetch).sandboxes.create();

    expect(Array.isArray(sbx.devices)).toBe(true);
    expect([...sbx.devices]).toEqual([phone]);
    expect(sbx.devices[0]?.id).toBe("dev_1");
    expect(sbx.devices.map((d) => d.kind)).toEqual(["android_phone"]);
    expect(JSON.stringify(sbx.devices)).toBe(JSON.stringify([phone]));
  });

  it("takes a screenshot as image bytes", async () => {
    const { fetch, calls } = fakeFetch(json(201, { ...sandbox, devices: [phone] }), png);
    const sbx = await client(fetch).sandboxes.create();

    const shot = await sbx.devices.screenshot("dev_1");

    expect(shot).toEqual(new Uint8Array([0x89, 0x50, 0x4e, 0x47]));
    expect(calls[1]!.url).toBe("http://api.test/v1/sandboxes/sbx_1/devices/dev_1/screen");
    expect(calls[1]!.init.method).toBe("GET");
  });

  it("sends taps, swipes, text and keys as one input each", async () => {
    const ok = json(200, { ok: true });
    const { fetch, calls } = fakeFetch(json(201, { ...sandbox, devices: [phone] }), ok);
    const sbx = await client(fetch).sandboxes.create();

    await sbx.devices.tap("dev_1", 540, 1200);
    await sbx.devices.swipe("dev_1", 540, 1800, 540, 400);
    await sbx.devices.type("dev_1", "hello");
    await sbx.devices.key("dev_1", "home");

    const inputs = calls.slice(1);
    expect(inputs.map((c) => [c.init.method, c.url])).toEqual(
      Array(4).fill(["POST", "http://api.test/v1/sandboxes/sbx_1/devices/dev_1/input"]),
    );
    expect(inputs.map((c) => JSON.parse(c.init.body as string))).toEqual([
      { type: "tap", x: 540, y: 1200 },
      { type: "swipe", x1: 540, y1: 1800, x2: 540, y2: 400 },
      { type: "text", text: "hello" },
      { type: "key", key: "home" },
    ]);
  });

  it("waits for a booting device, then answers", async () => {
    const { fetch, calls } = fakeFetch(json(201, { ...sandbox, devices: [phone] }), booting, booting, png);
    const sbx = await client(fetch).sandboxes.create();
    vi.useFakeTimers();

    const shot = sbx.devices.screenshot("dev_1");
    await vi.runAllTimersAsync();

    expect(await shot).toHaveLength(4);
    expect(calls).toHaveLength(4);
  });

  it("gives up on a device still booting after deviceBootTimeout", async () => {
    const { fetch, calls } = fakeFetch(json(201, { ...sandbox, devices: [phone] }), booting);
    const sp = new SandboxPlease({ apiKey: "sp-test", baseURL: "http://api.test", fetch, deviceBootTimeout: 5000 });
    const sbx = await sp.sandboxes.create();
    vi.useFakeTimers();

    const tap = sbx.devices.tap("dev_1", 1, 2).catch((e: unknown) => e);
    await vi.runAllTimersAsync();

    expect(await tap).toMatchObject({ status: 409, code: "device_booting" });
    expect(calls).toHaveLength(1 + 5);
  });

  it("does not wait on other errors", async () => {
    const { fetch, calls } = fakeFetch(json(201, sandbox), json(404, { error: { code: "not_found", message: "x" } }));
    const sbx = await client(fetch).sandboxes.create();

    await expect(sbx.devices.key("dev_9", "back")).rejects.toBeInstanceOf(NotFoundError);
    expect(calls).toHaveLength(2);
  });
});

describe("network", () => {
  it("locks the network down and lists the providers that cannot", async () => {
    const skipped = [{ provider: "sprites", reason: "network_policy_unsupported" }];
    const refused = { error: { code: "no_eligible_provider", message: "x", details: { skipped } } };
    const { fetch, calls } = fakeFetch(json(201, sandbox), json(400, refused));
    const sp = client(fetch);

    await sp.sandboxes.create({ network: { allow: ["pypi.org"] }, provider: { require: ["registries"] } });
    expect(JSON.parse(calls[0]!.init.body as string)).toEqual({
      network: { allow: ["pypi.org"] },
      provider: { require: ["registries"] },
    });

    const err = await sp.sandboxes
      .create({ network: "deny-all", provider: { only: ["sprites"] } })
      .catch((e: unknown) => e);
    expect(err).toBeInstanceOf(NoEligibleProviderError);
    expect((err as NoEligibleProviderError).skipped).toEqual(skipped);
  });
});

describe("templates", () => {
  it("lists templates, for one provider when asked", async () => {
    const list = {
      data: [{ name: "my-app", provider: "e2b", source: "yours", size: null, tools: [], usable_on: ["byok"] }],
      providers: [{ id: "e2b", any_image: false, yours: "listed" }],
    };
    const { fetch, calls } = fakeFetch(json(200, list));
    const sp = client(fetch);
    expect(await sp.templates.list({ provider: "e2b" })).toEqual(list);
    expect(calls.map((c) => `${c.init.method} ${c.url}`)).toEqual(["GET http://api.test/v1/templates?provider=e2b"]);
  });
});

describe("live view", () => {
  const link = {
    url: "https://sandboxplease.com/live/sbx_1#t=abc",
    kind: "browser",
    view_only: true,
    expires_at: "2026-12-03T13:00:00.000Z",
  };

  it("asks for a link with the kind and view-only flag and returns it", async () => {
    const { fetch, calls } = fakeFetch(json(201, sandbox), json(200, link));
    const sbx = await client(fetch).sandboxes.create();
    expect(await sbx.liveView({ kind: "browser", viewOnly: true })).toEqual(link);
    expect(`${calls[1]!.init.method} ${calls[1]!.url}`).toBe("POST http://api.test/v1/sandboxes/sbx_1/live-view");
    expect(JSON.parse(calls[1]!.init.body as string)).toEqual({ kind: "browser", view_only: true });
  });

  it("leaves the defaults to the API", async () => {
    const { fetch, calls } = fakeFetch(json(201, sandbox), json(200, { ...link, kind: "desktop", view_only: false }));
    const sbx = await client(fetch).sandboxes.create();
    expect((await sbx.liveView()).kind).toBe("desktop");
    expect(JSON.parse(calls[1]!.init.body as string)).toEqual({});
  });

  it("asks for a device's live view with its id", async () => {
    const device = { ...link, kind: "device", view_only: false };
    const { fetch, calls } = fakeFetch(json(201, sandbox), json(200, device), json(200, device));
    const sbx = await client(fetch).sandboxes.create();
    expect(await sbx.liveView({ kind: "device", deviceId: "dev_1", viewOnly: false })).toEqual(device);
    expect(JSON.parse(calls[1]!.init.body as string)).toEqual({ kind: "device", view_only: false, device_id: "dev_1" });
    expect((await sbx.liveView({ deviceId: "dev_1" })).kind).toBe("device");
    expect(JSON.parse(calls[2]!.init.body as string)).toEqual({ kind: "device", device_id: "dev_1" });
  });

  it("refuses a device live view without a device id, and a device id on another kind, before any request", async () => {
    const { fetch, calls } = fakeFetch(json(201, sandbox));
    const sbx = await client(fetch).sandboxes.create();
    await expect(sbx.liveView({ kind: "device" })).rejects.toMatchObject({ status: 0, code: "invalid_request" });
    await expect(sbx.liveView({ kind: "browser", deviceId: "dev_1" })).rejects.toBeInstanceOf(InvalidRequestError);
    expect(calls).toHaveLength(1);
  });

  it("surfaces a sandbox without a desktop as an error with the API's hint", async () => {
    const error = { code: "unsupported", message: "e2b has no live view", hint: "Create the sandbox with ..." };
    const { fetch } = fakeFetch(json(201, sandbox), json(400, { error }));
    const sbx = await client(fetch).sandboxes.create();
    await expect(sbx.liveView()).rejects.toMatchObject({ status: 400, code: "unsupported", hint: error.hint });
  });
});

describe("snapshots", () => {
  const snapshot = { id: "snap_1", sandbox_id: "sbx_1", provider: "e2b", kind: "fork", status: "ready" };

  it("snapshots a sandbox, lists and deletes the snapshot", async () => {
    const { fetch, calls } = fakeFetch(
      json(201, sandbox),
      json(201, snapshot),
      json(200, { data: [snapshot] }),
      json(200, { ...snapshot, status: "deleted" }),
    );
    const sp = client(fetch);
    const snap = await (await sp.sandboxes.create()).snapshot();
    expect(snap).toEqual(snapshot);
    expect(await sp.snapshots.list()).toEqual([snapshot]);
    expect((await sp.snapshots.delete(snap.id)).status).toBe("deleted");
    expect(calls.slice(1).map((c) => `${c.init.method} ${c.url}`)).toEqual([
      "POST http://api.test/v1/sandboxes/sbx_1/snapshot",
      "GET http://api.test/v1/snapshots",
      "DELETE http://api.test/v1/snapshots/snap_1",
    ]);
  });

  it("starts count sandboxes from a snapshot and returns them all", async () => {
    const copies = [1, 2].map((n) => ({ ...sandbox, id: `sbx_${n}`, from_snapshot: "snap_1" }));
    const { fetch, calls } = fakeFetch(json(201, { data: copies }));
    const sandboxes = await client(fetch).sandboxes.create({ fromSnapshot: "snap_1", count: 2 });
    expect(JSON.parse(calls[0]!.init.body as string)).toEqual({ from_snapshot: "snap_1", count: 2 });
    expect(sandboxes.map((s) => [s.id, s.fromSnapshot])).toEqual([
      ["sbx_1", "snap_1"],
      ["sbx_2", "snap_1"],
    ]);
  });

  it("refuses to start from an expired snapshot with a NotFoundError", async () => {
    const expired = json(410, { error: { code: "snapshot_expired", message: "Snapshot snap_1 expired" } });
    const err = await client(fakeFetch(expired).fetch)
      .sandboxes.create({ fromSnapshot: "snap_1" })
      .catch((e: unknown) => e);
    expect(err).toBeInstanceOf(NotFoundError);
    expect(err).toMatchObject({ status: 410, code: "snapshot_expired" });
  });
});

describe("version", () => {
  it("matches package.json", async () => {
    const pkg = JSON.parse(await readFile(new URL("../package.json", import.meta.url), "utf8")) as { version: string };
    expect(VERSION).toBe(pkg.version);
  });
});

describe("builds", () => {
  const build = (status: string, extra: Record<string, unknown> = {}) => ({
    id: "bld_1",
    sandbox_id: "sbx_1",
    platform: "android",
    status,
    created_at: "2026-12-03T10:00:00Z",
    started_at: null,
    ended_at: null,
    duration_s: null,
    incremental: null,
    exit_code: null,
    installed_on: null,
    install_error: null,
    cancel_reason: null,
    error: null,
    ...extra,
  });
  const routes = (calls: { url: string; init: RequestInit }[]) =>
    calls.map((c) => `${c.init.method} ${c.url.replace("http://api.test", "")}`);

  it("starts a build with the API's field names and reads it, its list, its log and its cancel", async () => {
    const list = { builds: [build("running")], builders: [] };
    const { fetch, calls } = fakeFetch(
      json(201, sandbox),
      json(202, { ...build("syncing"), excluded: [".env"] }),
      json(200, build("running")),
      json(200, list),
      () => new Response("BUILD SUCCESSFUL\n", { headers: { "content-type": "text/plain" } }),
      json(200, build("cancelled", { cancel_reason: "user" })),
    );
    const sbx = await client(fetch).sandboxes.create();
    const started = await sbx.builds.create({
      platform: "android",
      path: "/home/user/app",
      install: "none",
      timeout: 600,
      includeSecrets: true,
      android: { task: "assembleRelease" },
    });
    expect(started.excluded).toEqual([".env"]);
    expect(JSON.parse(calls[1]!.init.body as string)).toEqual({
      platform: "android",
      path: "/home/user/app",
      install: "none",
      timeout_s: 600,
      include_secrets: true,
      android: { task: "assembleRelease" },
    });
    expect((await sbx.builds.get("bld_1")).status).toBe("running");
    expect(await sbx.builds.list()).toEqual(list);
    expect(await sbx.builds.logs("bld_1")).toBe("BUILD SUCCESSFUL\n");
    expect((await sbx.builds.cancel("bld_1")).cancel_reason).toBe("user");
    expect(routes(calls)).toEqual([
      "POST /v1/sandboxes",
      "POST /v1/sandboxes/sbx_1/builds",
      "GET /v1/sandboxes/sbx_1/builds/bld_1",
      "GET /v1/sandboxes/sbx_1/builds",
      "GET /v1/sandboxes/sbx_1/builds/bld_1/logs",
      "POST /v1/sandboxes/sbx_1/builds/bld_1/cancel",
    ]);
  });

  it("waits until the build ended and returns its errors", async () => {
    const failed = build("failed", { errors: [{ file: "App.kt", line: 3, col: 1, message: "boom" }], log_tail: "x" });
    const { fetch, calls } = fakeFetch(
      json(201, sandbox),
      json(200, build("syncing")),
      json(200, build("running")),
      json(200, failed),
    );
    const sbx = await client(fetch).sandboxes.create();
    expect(await sbx.builds.wait("bld_1", { intervalMs: 1 })).toEqual(failed);
    expect(calls).toHaveLength(4);
  });

  it("throws wait_timeout without cancelling the build", async () => {
    const { fetch, calls } = fakeFetch(json(201, sandbox), json(200, build("running")));
    const sbx = await client(fetch).sandboxes.create();
    const error = await sbx.builds.wait("bld_1", { timeoutMs: 20, intervalMs: 5 }).catch((e) => e);
    expect(error).toMatchObject({ code: "wait_timeout", status: 0 });
    expect(routes(calls).filter((c) => c.endsWith("/cancel"))).toEqual([]);
  });

  it("throws the API's refusals as typed errors", async () => {
    const refusal = (code: string) => ({ error: { code, message: code, hint: "replace: true" } });
    const { fetch } = fakeFetch(
      json(201, sandbox),
      json(422, refusal("feature_not_supported")),
      json(409, refusal("build_busy")),
      json(404, refusal("not_found")),
    );
    const sbx = await client(fetch).sandboxes.create();
    const options = { platform: "ios", path: "/app" } as const;
    await expect(sbx.builds.create(options)).rejects.toBeInstanceOf(InvalidRequestError);
    await expect(sbx.builds.create(options)).rejects.toMatchObject({ status: 409, code: "build_busy" });
    await expect(sbx.builds.get("bld_x")).rejects.toBeInstanceOf(NotFoundError);
  });
});
