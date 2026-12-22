import {
  AuthenticationError,
  CommandError,
  errorFromStreamEvent,
  InvalidRequestError,
  SandboxPleaseError,
  surface,
} from "./errors.js";
import { Http } from "./http.js";
import { ndjson } from "./ndjson.js";
import type {
  BaseImage,
  Build,
  BuildCreateOptions,
  BuildList,
  BuildWaitOptions,
  Catalog,
  CreateSandboxesParams,
  CreateSandboxParams,
  Device,
  DeviceKey,
  ExecOptions,
  ExecResult,
  Fallback,
  FileEntry,
  Gpu,
  KeyInfo,
  KillAllParams,
  KillAllResult,
  ListTemplatesParams,
  LiveViewLink,
  LiveViewParams,
  NetworkPolicy,
  Quote,
  QuoteParams,
  Region,
  SandboxInfo,
  Snapshot,
  TemplateList,
} from "./types.js";

export interface SandboxPleaseOptions {
  /** Defaults to the `SANDBOXPLEASE_API_KEY` environment variable. */
  apiKey?: string;
  /** Defaults to `SANDBOXPLEASE_BASE_URL`, then `https://api.sandboxplease.com`. */
  baseURL?: string;
  /**
   * Milliseconds to wait for each response before failing with a `timeout` error. Default 60 000, and 120 000 for
   * `sandboxes.create`.
   */
  timeout?: number;
  /** Retries on 429, 5xx and network errors, with exponential backoff. Default 2. */
  maxRetries?: number;
  /** Milliseconds `sandbox.devices` calls keep retrying while a device is still booting. Default 60 000; 0 to not wait. */
  deviceBootTimeout?: number;
  fetch?: typeof fetch;
}

/** A running sandbox. Use `await using sbx = await sp.sandboxes.create()` to kill it automatically. */
export class Sandbox {
  readonly id: string;
  info: SandboxInfo;
  readonly files: Files;
  readonly ports: Ports;
  readonly builds: Builds;

  constructor(
    private readonly http: Http,
    info: SandboxInfo,
  ) {
    this.id = info.id;
    this.info = info;
    this.files = new Files(http, `/v1/sandboxes/${info.id}/files`);
    this.ports = new Ports(http, `/v1/sandboxes/${info.id}/ports`);
    this.builds = new Builds(http, `/v1/sandboxes/${info.id}/builds`);
  }

  /** Provider the router picked, e.g. `"e2b"`. */
  get provider(): string {
    return this.info.provider;
  }

  /**
   * Set when the first choice failed or was skipped and another provider serves the sandbox.
   *
   * @example
   * if (sbx.fallback) console.log(`Fell back from ${sbx.fallback.from} (${sbx.fallback.reason.replace("_", " ")}) to ${sbx.provider}`);
   */
  get fallback(): Fallback | null {
    const { fallback } = this.info;
    return typeof fallback === "object" ? fallback : null;
  }

  /**
   * Mobile devices attached to the sandbox, empty when none were asked: an array of them that also takes screenshots
   * and sends taps, swipes, text and keys. A pause releases them (they lose their ids); a resume boots new ones of the
   * same kinds.
   *
   * @example
   * const png = await sbx.devices.screenshot("dev_1");
   * await sbx.devices.tap("dev_1", 540, 1200);
   */
  get devices(): Devices {
    return new Devices(this.http, `/v1/sandboxes/${this.id}/devices`, this.info.devices ?? []);
  }

  /** Region the sandbox runs in, e.g. `"eu"`. */
  get region(): Region | null {
    return this.info.region;
  }

  get size(): { name: string; cpu: number; memoryGb: number } {
    const { name, cpu, memory_gb } = this.info.size;
    return { name, cpu, memoryGb: memory_gb };
  }

  /** GPUs attached at create, `null` without. */
  get gpu(): Gpu | null {
    return this.info.gpu ?? null;
  }

  /** List price in USD per hour, billed per second, GPUs included. */
  get pricePerHour(): number {
    return this.info.price_per_hour;
  }

  /** USD per started minute for the attached devices together, 0 without devices. */
  get devicePricePerMinute(): number {
    return this.info.device_price_per_minute ?? 0;
  }

  /** Milliseconds from the create request to a sandbox ready to exec. */
  get coldStartMs(): number {
    return this.info.cold_start_ms;
  }

  /** The sandbox's id at its provider: pass it to the vendor's SDK for features SandboxPlease does not route. */
  get providerSandboxId(): string {
    return this.info.provider_sandbox_id;
  }

  /** Non-secret fields of the provider's create response, e.g. E2B's `sandboxID` and `domain`. */
  get providerMetadata(): Record<string, unknown> {
    return this.info.provider_metadata;
  }

  get status(): SandboxInfo["status"] {
    return this.info.status;
  }

  /** Id of the snapshot the sandbox started from, `null` otherwise. */
  get fromSnapshot(): string | null {
    return this.info.from_snapshot ?? null;
  }

  /** The network policy the provider enforces, `"allow-all"` unless the create locked it down. */
  get network(): NetworkPolicy {
    return this.info.network ?? "allow-all";
  }

  /** Seconds without a call before the sandbox is killed, `null` when off. */
  get idleTimeout(): number | null {
    return this.info.idle_timeout ?? null;
  }

  /**
   * Run a shell command and wait for it to finish. A non-zero exit code is returned, not thrown,
   * unless you pass `check: true`.
   *
   * @example
   * const { stdout } = await sbx.exec("python3 -c 'print(1 + 1)'", { check: true });
   */
  exec(cmd: string, options: ExecOptions = {}): Promise<ExecResult> {
    return surface(this.run(cmd, options));
  }

  private async run(cmd: string, options: ExecOptions): Promise<ExecResult> {
    const { onStdout, onStderr, check, execOptions, ...rest } = options;
    const res = await this.http.raw("POST", `/v1/sandboxes/${this.id}/exec`, {
      body: { cmd, ...rest, ...(execOptions ? { exec_options: execOptions } : {}), stream: true },
    });
    const result: ExecResult = { stdout: "", stderr: "", exitCode: -1 };
    for await (const event of ndjson(res.body!)) {
      const e = event as { type: string; data?: string; exit_code?: number; code?: string; message?: string };
      if (e.type === "stdout") {
        result.stdout += e.data;
        onStdout?.(e.data!);
      } else if (e.type === "stderr") {
        result.stderr += e.data;
        onStderr?.(e.data!);
      } else if (e.type === "exit") result.exitCode = e.exit_code!;
      else if (e.type === "error") throw errorFromStreamEvent(e, res.headers.get("x-request-id") ?? undefined);
    }
    if (check && result.exitCode !== 0) throw new CommandError(cmd, result.exitCode, result.stdout, result.stderr);
    return result;
  }

  /**
   * Pause billing and freeze the sandbox. Needs a provider with the `pause` feature. Mobile devices cannot keep their
   * state: a pause releases them and `resume()` boots new ones of the same kinds.
   */
  pause(): Promise<void> {
    return surface(this.update("POST", "/pause"));
  }

  resume(): Promise<void> {
    return surface(this.update("POST", "/resume"));
  }

  /**
   * Copy the sandbox, which keeps running, to start new sandboxes from. Needs a provider with the `fork` or `snapshot`
   * feature. The snapshot expires after 7 days; delete it sooner with `sp.snapshots.delete(id)`.
   *
   * @example
   * const snap = await sbx.snapshot();
   * const copies = await sp.sandboxes.create({ fromSnapshot: snap.id, count: 5 });
   */
  snapshot(): Promise<Snapshot> {
    return surface(this.http.json("POST", `/v1/sandboxes/${this.id}/snapshot`));
  }

  /**
   * A link for a person to watch and control the sandbox's desktop, only its browser, or one of its mobile devices
   * (`deviceId`), live in their web browser. Give it to the human: it works for an hour and anyone with it sees the
   * screen. A desktop needs a sandbox created with `provider: { require: ["live_view"] }`, or with the desktop
   * template the catalog names.
   *
   * @example
   * const { url } = await sbx.liveView({ viewOnly: true });
   * console.log(`Watch the sandbox at ${url}`);
   */
  liveView(params: LiveViewParams = {}): Promise<LiveViewLink> {
    const { viewOnly, deviceId } = params;
    const kind = params.kind ?? (deviceId !== undefined ? "device" : undefined);
    if ((kind === "device") !== (deviceId !== undefined)) {
      const message =
        deviceId === undefined ? "A device live view needs a deviceId" : `A ${kind} live view takes no deviceId`;
      return surface(
        Promise.reject(
          new InvalidRequestError(0, "invalid_request", message, {
            hint: 'Pass kind: "device" with the deviceId of a device in sbx.devices, or neither',
          }),
        ),
      );
    }
    return surface(
      this.http.json("POST", `/v1/sandboxes/${this.id}/live-view`, {
        body: {
          ...(kind ? { kind } : {}),
          ...(viewOnly !== undefined ? { view_only: viewOnly } : {}),
          ...(deviceId !== undefined ? { device_id: deviceId } : {}),
        },
        retry: true,
      }),
    );
  }

  /** Stop the sandbox and its billing. Safe to call twice. */
  kill(): Promise<void> {
    return surface(this.update("DELETE", ""));
  }

  private async update(method: "POST" | "DELETE", action: string): Promise<void> {
    this.info = await this.http.json(method, `/v1/sandboxes/${this.id}${action}`, { retry: method === "DELETE" });
  }

  async [Symbol.asyncDispose](): Promise<void> {
    if (this.info.status !== "killed") await this.kill();
  }
}

export class Files {
  constructor(
    private readonly http: Http,
    private readonly base: string,
  ) {}

  private url(path: string, list = false): string {
    return `${this.base}?path=${encodeURIComponent(path)}${list ? "&list" : ""}`;
  }

  /** Create or overwrite a file; parent directories are created. */
  write(path: string, content: string | Uint8Array): Promise<void> {
    return surface(this.http.raw("PUT", this.url(path), { body: content, retry: true }).then(() => undefined));
  }

  read(path: string): Promise<string> {
    return surface(this.http.raw("GET", this.url(path), { retry: true }).then((res) => res.text()));
  }

  readBytes(path: string): Promise<Uint8Array> {
    return surface(
      this.http
        .raw("GET", this.url(path), { retry: true })
        .then(async (res) => new Uint8Array(await res.arrayBuffer())),
    );
  }

  list(path: string): Promise<FileEntry[]> {
    return surface(
      this.http.json<{ data: FileEntry[] }>("GET", this.url(path, true), { retry: true }).then((r) => r.data),
    );
  }
}

export class Ports {
  constructor(
    private readonly http: Http,
    private readonly base: string,
  ) {}

  /** Public URL that reaches `port` inside the sandbox. Needs a provider with the `ports` feature. */
  url(port: number): Promise<string> {
    return surface(this.http.json<{ url: string }>("GET", `${this.base}/${port}`, { retry: true }).then((r) => r.url));
  }
}

const ENDED = new Set<Build["status"]>(["succeeded", "failed", "cancelled", "timed_out", "lost"]);

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/**
 * Android and iOS app builds from source in the sandbox, installed on its device. Only Minitap Machines sandboxes
 * build apps: a sandbox with devices runs there, or create it with `sandbox: "minisandbox"`. A builder bills per started
 * minute from its first build until 10 minutes without a build; `list()` shows its price and cost.
 */
export class Builds {
  constructor(
    private readonly http: Http,
    private readonly base: string,
  ) {}

  /**
   * Start a build and return at once, while it runs. Wait for it with `wait(build.id)`.
   *
   * @example
   * const build = await sbx.builds.create({ platform: "android", path: "/home/user/app" });
   * const done = await sbx.builds.wait(build.id);
   * if (done.status !== "succeeded") console.log(done.errors, done.log_tail);
   */
  create(options: BuildCreateOptions): Promise<Build> {
    const { timeout, includeSecrets, ...rest } = options;
    const body = {
      ...rest,
      ...(timeout !== undefined ? { timeout_s: timeout } : {}),
      ...(includeSecrets !== undefined ? { include_secrets: includeSecrets } : {}),
    };
    return surface(this.http.json<Build>("POST", this.base, { body, timeout: 900_000 }));
  }

  /** The build, with its compiler `errors` and `log_tail` once it ended. */
  get(id: string): Promise<Build> {
    return surface(this.http.json<Build>("GET", `${this.base}/${encodeURIComponent(id)}`, { retry: true }));
  }

  /** The sandbox's builds, newest first, and its builders with their price and cost. */
  list(): Promise<BuildList> {
    return surface(this.http.json<BuildList>("GET", this.base, { retry: true }));
  }

  /** The full log of an ended build. A running build throws with code `build_running`: `wait()` for it first. */
  logs(id: string): Promise<string> {
    const path = `${this.base}/${encodeURIComponent(id)}/logs`;
    return surface(this.http.raw("GET", path, { retry: true }).then((res) => res.text()));
  }

  cancel(id: string): Promise<Build> {
    return surface(this.http.json<Build>("POST", `${this.base}/${encodeURIComponent(id)}/cancel`, { retry: true }));
  }

  /**
   * Read the build every `intervalMs` until it ended, and return it. After `timeoutMs` it throws a
   * `SandboxPleaseError` with code `wait_timeout` and leaves the build running.
   */
  wait(id: string, options: BuildWaitOptions = {}): Promise<Build> {
    return surface(this.poll(id, options.timeoutMs ?? 2_700_000, options.intervalMs ?? 3000));
  }

  private async poll(id: string, timeoutMs: number, intervalMs: number): Promise<Build> {
    const deadline = Date.now() + timeoutMs;
    for (;;) {
      const build = await this.get(id);
      if (ENDED.has(build.status)) return build;
      if (Date.now() + intervalMs > deadline) {
        throw new SandboxPleaseError(0, "wait_timeout", `Build ${id} is still ${build.status} after ${timeoutMs}ms`, {
          hint: "The build keeps running: wait for it again, or cancel it with builds.cancel(id)",
        });
      }
      await sleep(intervalMs);
    }
  }
}

/**
 * The devices attached to a sandbox, as an array, with calls that drive one live. Coordinates are pixels of the
 * device's screenshot. While a device is still booting, each call retries until the client's `deviceBootTimeout`,
 * then throws the `device_booting` error.
 */
export class Devices extends Array<Device> {
  static override get [Symbol.species](): ArrayConstructor {
    return Array;
  }

  readonly #http: Http;
  readonly #base: string;

  constructor(http: Http, base: string, devices: Device[]) {
    super();
    this.#http = http;
    this.#base = base;
    this.push(...devices);
  }

  /** The device's current screen as image bytes (PNG). */
  screenshot(deviceId: string): Promise<Uint8Array> {
    const shot = this.whenBooted(() =>
      this.#http.raw("GET", `${this.#base}/${encodeURIComponent(deviceId)}/screen`, { retry: true }),
    );
    return surface(shot.then(async (res) => new Uint8Array(await res.arrayBuffer())));
  }

  /** Tap at (`x`, `y`). */
  tap(deviceId: string, x: number, y: number): Promise<void> {
    return this.input(deviceId, { type: "tap", x, y });
  }

  /** Swipe from (`x1`, `y1`) to (`x2`, `y2`). */
  swipe(deviceId: string, x1: number, y1: number, x2: number, y2: number): Promise<void> {
    return this.input(deviceId, { type: "swipe", x1, y1, x2, y2 });
  }

  /** Type `text` (1 to 1000 characters) into the focused field. */
  type(deviceId: string, text: string): Promise<void> {
    return this.input(deviceId, { type: "text", text });
  }

  /** Press a key. `"back"` exists on Android only. */
  key(deviceId: string, key: DeviceKey): Promise<void> {
    return this.input(deviceId, { type: "key", key });
  }

  private input(deviceId: string, body: Record<string, unknown>): Promise<void> {
    const sent = this.whenBooted(() =>
      this.#http.json("POST", `${this.#base}/${encodeURIComponent(deviceId)}/input`, { body }),
    );
    return surface(sent.then(() => undefined));
  }

  private async whenBooted<T>(request: () => Promise<T>): Promise<T> {
    let waited = 0;
    for (let attempt = 0; ; attempt++) {
      try {
        return await request();
      } catch (error) {
        const delay = Math.min(500 * 2 ** attempt, 4000, this.#http.deviceBootTimeout - waited);
        if (!(error instanceof SandboxPleaseError && error.code === "device_booting") || delay <= 0) throw error;
        await this.#http.sleep(delay);
        waited += delay;
      }
    }
  }
}

export class Sandboxes {
  constructor(private readonly http: Http) {}

  /**
   * Start `count` sandboxes in one call: all of them, or none.
   *
   * @example
   * const copies = await sp.sandboxes.create({ fromSnapshot: snap.id, count: 5 });
   */
  create(params: CreateSandboxesParams): Promise<Sandbox[]>;
  /**
   * Start a sandbox on the best provider for `params`. Retries are safe: every call carries an
   * idempotency key, so a retried request never starts a second sandbox.
   *
   * @example
   * const sbx = await sp.sandboxes.create({ provider: { sort: "price", require: ["ports"] } });
   */
  create(params?: CreateSandboxParams): Promise<Sandbox>;
  create(params: CreateSandboxParams & { count?: number } = {}): Promise<Sandbox | Sandbox[]> {
    const { providerOptions, fromSnapshot, idleTimeout, ...rest } = params;
    const created = this.http.json<SandboxInfo | { data: SandboxInfo[] }>("POST", "/v1/sandboxes", {
      body: {
        ...rest,
        ...(idleTimeout ? { idle_timeout: idleTimeout } : {}),
        ...(providerOptions ? { provider_options: providerOptions } : {}),
        ...(fromSnapshot ? { from_snapshot: fromSnapshot } : {}),
      },
      headers: { "idempotency-key": crypto.randomUUID() },
      retry: true,
      timeout: this.http.createTimeout,
    });
    return surface(
      created.then((r) => ("data" in r ? r.data.map((i) => new Sandbox(this.http, i)) : new Sandbox(this.http, r))),
    );
  }

  get(id: string): Promise<Sandbox> {
    const info = this.http.json<SandboxInfo>("GET", `/v1/sandboxes/${id}`, { retry: true });
    return surface(info.then((i) => new Sandbox(this.http, i)));
  }

  /** Sandboxes of this account that are still running or paused. */
  list(): Promise<Sandbox[]> {
    const page = this.http.json<{ data: SandboxInfo[] }>("GET", "/v1/sandboxes", { retry: true });
    return surface(page.then(({ data }) => data.map((info) => new Sandbox(this.http, info))));
  }

  /**
   * Kill every running or paused sandbox this key reaches, in one call: for when your agent lost track of its
   * sandboxes. An owner's or admin's key reaches the whole workspace, a member's key only that member's sandboxes.
   */
  killAll(params: KillAllParams = {}): Promise<KillAllResult> {
    const { olderThanHours, ...rest } = params;
    const body = { ...rest, ...(olderThanHours ? { older_than_hours: olderThanHours } : {}) };
    return surface(this.http.json<KillAllResult>("POST", "/v1/sandboxes/kill-all", { body, retry: true }));
  }
}

export class Snapshots {
  constructor(private readonly http: Http) {}

  /** Snapshots of this account that are ready to start sandboxes from. */
  list(): Promise<Snapshot[]> {
    return surface(this.http.json<{ data: Snapshot[] }>("GET", "/v1/snapshots", { retry: true }).then((r) => r.data));
  }

  get(id: string): Promise<Snapshot> {
    return surface(this.http.json("GET", `/v1/snapshots/${id}`, { retry: true }));
  }

  /** Delete the snapshot and bill its storage. Safe to call twice. */
  delete(id: string): Promise<Snapshot> {
    return surface(this.http.json("DELETE", `/v1/snapshots/${id}`, { retry: true }));
  }
}

export class Templates {
  constructor(private readonly http: Http) {}

  /** The templates each provider takes: sandboxplease/base, the provider's public ones, and your own on your key. */
  list(params: ListTemplatesParams = {}): Promise<TemplateList> {
    const query = params.provider ? `?provider=${encodeURIComponent(params.provider)}` : "";
    return surface(this.http.json<TemplateList>("GET", `/v1/templates${query}`, { retry: true }));
  }
}

const env = (name: string): string | undefined =>
  (globalThis as { process?: { env?: Record<string, string | undefined> } }).process?.env?.[name] || undefined;

export const DEFAULT_BASE_URL = "https://api.sandboxplease.com";
const DEFAULT_TIMEOUT_MS = 60_000;
const CREATE_TIMEOUT_MS = 120_000;

/**
 * SandboxPlease client. With `SANDBOXPLEASE_API_KEY` set, `new SandboxPlease()` needs no options.
 *
 * @example
 * const sp = new SandboxPlease();
 * await using sbx = await sp.sandboxes.create();
 * console.log((await sbx.exec("echo hi")).stdout);
 */
export class SandboxPlease {
  readonly sandboxes: Sandboxes;
  readonly snapshots: Snapshots;
  readonly templates: Templates;
  private readonly http: Http;

  constructor(options: SandboxPleaseOptions = {}) {
    const apiKey = options.apiKey ?? env("SANDBOXPLEASE_API_KEY");
    if (!apiKey) {
      const error = new AuthenticationError(0, "missing_api_key", "No API key found", {
        hint: "Create one at https://sandboxplease.com/settings/keys, then `export SANDBOXPLEASE_API_KEY=sp-v1-...` or pass new SandboxPlease({ apiKey })",
        docsURL: "https://sandboxplease.com/docs#quickstart",
      });
      Error.captureStackTrace?.(error, SandboxPlease);
      throw error;
    }
    this.http = new Http({
      apiKey,
      baseURL: (options.baseURL ?? env("SANDBOXPLEASE_BASE_URL") ?? DEFAULT_BASE_URL).replace(/\/+$/, ""),
      fetch: options.fetch ?? globalThis.fetch.bind(globalThis),
      timeout: options.timeout ?? DEFAULT_TIMEOUT_MS,
      createTimeout: options.timeout ?? CREATE_TIMEOUT_MS,
      maxRetries: options.maxRetries ?? 2,
      deviceBootTimeout: options.deviceBootTimeout ?? 60_000,
    });
    this.sandboxes = new Sandboxes(this.http);
    this.snapshots = new Snapshots(this.http);
    this.templates = new Templates(this.http);
  }

  /**
   * What `sandboxes.create(params)` would run and cost, without starting anything: the providers it would try, in
   * order, each with the size it really serves and its price per hour, and the others with why they were left out.
   * Quote before an expensive sandbox (GPUs, large sizes, devices) and tell the person the price.
   *
   * @example
   * const { candidates } = await sp.quote({ gpu: { type: "A100" }, duration: 3600 });
   * console.log(candidates[0]?.provider, candidates[0]?.price_per_hour.total);
   */
  quote(params: QuoteParams = {}): Promise<Quote> {
    const { providerOptions, idleTimeout, ...rest } = params;
    return surface(
      this.http.json<Quote>("POST", "/v1/quote", {
        body: {
          ...rest,
          ...(idleTimeout ? { idle_timeout: idleTimeout } : {}),
          ...(providerOptions ? { provider_options: providerOptions } : {}),
        },
        retry: true,
      }),
    );
  }

  /** Every provider with its sizes, prices, features and live latency. */
  catalog(): Promise<Catalog> {
    return surface(this.http.json("GET", "/v1/catalog", { retry: true }));
  }

  /** This key's account balance and what is left of its credit limit this period. Check it before a long job. */
  key(): Promise<KeyInfo> {
    return surface(this.http.json("GET", "/v1/key", { retry: true }));
  }

  /** `sandboxplease/base` on every provider: how it gets there, whether it runs there now, and its last verify. */
  baseImage(): Promise<BaseImage> {
    return surface(this.http.json("GET", "/v1/catalog/base-image", { retry: true }));
  }
}
