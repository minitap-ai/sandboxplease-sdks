import type { CapabilityRequirements, CatalogCapabilities, RequireName } from "./capabilities.js";
import type { ExecProviderOptions, ProviderOptions } from "./provider-options.js";

export type * from "./capabilities.js";
export type * from "./provider-options.js";

/**
 * `fork` copies a sandbox with its memory and running processes, `snapshot` with its filesystem only.
 * `internet` and `registries` are measured daily: open internet, or at least PyPI and npm.
 */
export type Feature =
  | "pause"
  | "ports"
  | "fork"
  | "snapshot"
  | "custom_image"
  | "mobile_devices"
  | "internet"
  | "registries";

/**
 * What the sandbox may reach: everything, nothing, or only these domains (`*.` wildcards), IPs and CIDR ranges.
 * Private, loopback and metadata addresses always stay blocked. Routes only to providers that enforce it.
 */
export type NetworkPolicy = "allow-all" | "deny-all" | { allow: string[] };

/** A provider's measured internet access and the lockdowns it can enforce. */
export interface ProviderNetwork {
  /** What a sandbox on its default image reaches, measured daily; `null` until measured. */
  internet: "open" | "registries" | "none" | null;
  checked_at: string | null;
  /** Can enforce `"deny-all"`. */
  lockdown: boolean;
  /** Can enforce an `allow` list. */
  allowlist: boolean;
  allow_domains: boolean;
  allow_cidrs: boolean;
}
export type Region = "eu" | "us";
export type SizeName = "small" | "standard" | "large";

export interface ProviderPreferences {
  /** Providers to try first, in this order. */
  order?: string[];
  /** Never route outside these providers. */
  only?: string[];
  ignore?: string[];
  /**
   * Only providers with every listed capability: names (`["pause", "gpu"]`) or values and minimums
   * (`{ gpu: "H100", vcpu: 8, arch: "arm64" }`). Every capability: https://sandboxplease.com/docs/capabilities
   */
  require?: RequireName[] | CapabilityRequirements;
  sort?: "price" | "latency";
  /** Try the next provider when one fails. Default true. */
  allow_fallbacks?: boolean;
  /** Only providers that run in this region. */
  region?: Region;
}

/**
 * Cloud mobile device kinds. `android_physical`, `android_tv` and `iphone_physical` are coming soon: asking for one
 * throws `FeatureNotLiveError` (its `comingSoon` names them) and records your interest.
 */
export type DeviceKind =
  | "android_phone"
  | "android_tablet"
  | "ios_simulator"
  | "ipad"
  | "apple_watch"
  | "iphone_duo"
  | "android_physical"
  | "android_tv"
  | "iphone_physical";

export interface GpuRequest {
  /** A model such as `"T4"`, `"L4"`, `"A100"`, `"H100"`, `"B200"`, or `"any"` (the default). */
  type?: string;
  /** 1 to 8, default 1. */
  count?: number;
  /** Only models with at least this much memory per GPU. */
  min_vram_gb?: number;
}

export interface Gpu {
  type: string;
  count: number;
  vram_gb: number;
}

export interface CatalogGpu {
  type: string;
  vram_gb: number;
  max_count: number;
  /** The provider's list price for one GPU, in USD per hour, on top of the sandbox size. */
  price_per_gpu_hour: number;
  /** vCPUs and memory that come with each GPU and replace the sandbox size, priced per GPU on top. */
  bundled: { vcpu: number; memory_gb: number; price_per_hour: number } | null;
  source: string;
}

export interface DeviceRequest {
  kind: DeviceKind;
  /** Major OS version, e.g. `"15"` for Android or `"27"` for iOS. Latest when left out. */
  os_version?: string;
}

export interface Device {
  /**
   * Names the device to miniSandbox's device tool inside the sandbox. Absent while the sandbox is paused: the pause
   * released the device and resume boots a new one of the same kind.
   */
  id?: string;
  kind: DeviceKind;
  model?: string;
  os_version?: string;
}

export interface CreateSandboxParams {
  /** `"auto"` (default), a provider (`"e2b"`) or a provider and size (`"e2b/large"`). */
  sandbox?: string;
  /** A generic size, a provider's own size name (`"e2b/4cpu-8gb"` sizes in the catalog), or exact vCPUs and memory. */
  size?: SizeName | (string & {}) | { cpu: number; memory_gb: number };
  /** How the router picks and falls back between providers. */
  provider?: ProviderPreferences;
  /** Seconds before the sandbox is killed automatically. */
  timeout?: number;
  /** Kill the sandbox after this many seconds without a call on it (a command counts until it ends). Off by default. */
  idleTimeout?: number;
  /** An image or template; `sandboxplease/base` by default, `"provider-default"` for the provider's own. */
  template?: string;
  env?: Record<string, string>;
  /**
   * Native create fields per provider, e.g. `{ e2b: { metadata: { team: "ml" } } }`. Only the picked
   * provider's entry is sent, so one request can carry options for every fallback.
   */
  providerOptions?: ProviderOptions;
  /**
   * Cloud mobile devices attached to the sandbox, driven from inside it with miniSandbox's device tool. At most 3 per
   * sandbox (more throws `InvalidRequestError` with code `too_many_devices`) and 10 attached at once per workspace
   * (more throws `DeviceLimitError`, also on `resume()`); contact support for more. Only miniSandbox sandboxes take
   * devices: the sandbox runs on `minisandbox`, and naming another provider throws `InvalidRequestError`. Private
   * beta: throws `FeatureNotLiveError` until your account is in.
   */
  devices?: DeviceRequest[];
  /**
   * GPUs to attach, e.g. `{ type: "H100", count: 2 }`. The sandbox runs on the cheapest provider offering them and
   * the GPUs bill on credits at its list price per GPU-hour. Every offer: `sp.catalog()` (`gpus`) or /gpus.
   */
  gpu?: GpuRequest;
  /** Lock the sandbox's network down, e.g. `{ allow: ["pypi.org", "*.github.com"] }`. See {@link NetworkPolicy}. */
  network?: NetworkPolicy;
  /**
   * Start from a snapshot taken with `sandbox.snapshot()`. The copy runs on the snapshot's provider, size and region,
   * so `size` and `template` are refused and `sandbox` may only be `"auto"` or that provider.
   */
  fromSnapshot?: string;
}

/** Start `count` sandboxes (1 to 20) in one call: all of them start, or none. */
export interface CreateSandboxesParams extends CreateSandboxParams {
  count: number;
}

/** What {@link SandboxPlease.quote} prices: the body of `sandboxes.create()`, without `fromSnapshot` or `count`. */
export interface QuoteParams extends Omit<CreateSandboxParams, "fromSnapshot"> {
  /** Seconds to estimate the cost of, e.g. `3600`: fills `estimate` on every candidate. */
  duration?: number;
}

/** A provider `sandboxes.create()` with the same params would try, and what it would bill. */
export interface QuoteCandidate {
  provider: string;
  name: string;
  /** `"provider/size"`, as `sandboxes.create({ sandbox })` takes it. */
  sandbox: string;
  billing: "credits" | "byok";
  region: Region | null;
  /** The vCPUs and memory the provider really serves for the size asked. */
  size: { name: string; cpu: number; memory_gb: number };
  gpu: { type: string; count: number; vram_gb: number } | null;
  /** USD per hour; `total` is the rate the sandbox bills while it runs. */
  price_per_hour: { compute: number; gpu: number; devices: number; total: number };
  /** How the provider rounds run time; `boot: false` when it does not bill the time the sandbox takes to start. */
  billed_per: { increment_s: number; minimum_s: number; boot: boolean };
  /** Cost of `duration` seconds, rounded the way the provider bills; `null` without `duration`. */
  estimate: { duration_s: number; cost: number } | null;
  /** Charges the price leaves out, e.g. egress. */
  unmetered_charges: string[];
  cold_start_p50_ms: number | null;
  /** Seconds the sandbox would live: `timeout`, shortened by your key's lifetime rules. */
  lifetime_s: number;
}

/** A limit of your account, workspace or key that refuses this create or shortens the sandbox. */
export interface QuoteLimit {
  /** e.g. `"new_account_lifetime"`, `"max_sandboxes"`, `"credit_limit_usd"`. */
  limit: string;
  /** `true` when `sandboxes.create()` with the same params would fail with `code`. */
  refuses: boolean;
  code: string | null;
  message: string;
  /** How to lift it. */
  lift: string;
}

/** What makes a skipped provider usable: your own key, an enablement, credits back, health, balance or key policy. */
export type QuoteUnlock = "own_key" | "enablement" | "credits_paused" | "unhealthy" | "balance" | "key_policy";

export interface QuoteSkip extends Skipped {
  name: string;
  /** The reason in a sentence, e.g. "Modal runs only on your own provider key". */
  message: string;
  /** `null` when the provider cannot run the request at all. */
  unlock: QuoteUnlock | null;
}

export interface Quote {
  /** `"account"` with your key: your provider keys, routing defaults, key policy and balance count. */
  view: "public" | "account";
  /** Empty when nothing of yours limits this create. */
  limits: QuoteLimit[];
  /** In the order `sandboxes.create()` would try them: the first is the one it picks. */
  candidates: QuoteCandidate[];
  skipped: QuoteSkip[];
}

export interface Attempt {
  provider: string;
  ok: boolean;
  error?: string;
  /** Why the provider failed, when it did. */
  reason?: FallbackReason;
  latency_ms: number;
}

export interface Skipped {
  provider: string;
  reason: string;
}

/** Why the router left the provider it tried first. */
export type FallbackReason =
  | "network_policy_unsupported"
  | "no_internet"
  | "unsupported_feature"
  | "region"
  | "size"
  | "base_image_unavailable"
  | "no_credentials"
  | "unpriced"
  | "byok_only"
  | "low_funds"
  | "unhealthy"
  | "key_policy"
  | "private_template"
  | "insufficient_balance"
  | "ignored"
  | "plan_limit"
  | "rate_limited"
  | "auth_refused"
  | "no_capacity"
  | "timeout"
  | "unreachable"
  | "provider_error"
  | "adapter_error"
  | "unavailable";

export interface Fallback {
  /** The provider the router tried first, e.g. `"e2b"`. */
  from: string;
  reason: FallbackReason;
  /** What happened, in a sentence, e.g. "E2B refused the sandbox: plan limit reached". */
  message: string;
}

export interface SandboxInfo {
  id: string;
  sandbox: string;
  provider: string;
  /** The sandbox's id at its provider, for the vendor's own SDK. */
  provider_sandbox_id: string;
  /** Non-secret fields of the provider's create response: native id, URLs, region, image. */
  provider_metadata: Record<string, unknown>;
  /** Region the sandbox runs in: the requested `provider.region`, else the provider's default. */
  region: Region | null;
  /** `name` is the size asked for: a generic name, the provider's own, or `"custom"`. */
  size: { name: string; cpu: number; memory_gb: number };
  status: "running" | "paused" | "killed";
  billing: "credits" | "byok";
  price_per_hour: number;
  cost: number;
  /** USD per started minute for all attached devices together, 0 without devices. */
  device_price_per_minute: number;
  /** What the devices cost so far, included in `cost`. Billed on credits, even on your own provider key. */
  device_cost: number;
  /** Set when another provider than the first choice serves the sandbox, `null` otherwise. */
  fallback: Fallback | null;
  cold_start_ms: number;
  /** Mobile devices attached at create, empty when none were asked. */
  devices: Device[];
  /** GPUs attached at create, `null` without. */
  gpu: Gpu | null;
  /** Id of the snapshot the sandbox started from, `null` otherwise. */
  from_snapshot: string | null;
  started_at: string;
  expires_at: string;
  ended_at: string | null;
  /** Why it ended: `killed`, `lifetime_limit`, `idle`, `out_of_credits`, `key_limit`, `provider_gone`... */
  end_reason: string | null;
  /** Seconds without a call before it is killed, `null` when off. */
  idle_timeout: number | null;
  /** The network policy the provider enforces, `null` when the create did not set one. */
  network: NetworkPolicy | null;
  /** Every provider tried, in order. Only on the create response. */
  attempts?: Attempt[];
  /** Providers left out before trying, with why. Only on the create response. */
  skipped?: Skipped[];
}

/** A template a provider starts sandboxes from: pass `name` as `template` to `sandboxes.create()`. */
export interface Template {
  name: string;
  provider: string;
  /** `"sandboxplease"`: sandboxplease/base; `"public"`: the provider's own; `"yours"`: built by your provider account. */
  source: "sandboxplease" | "public" | "yours";
  /** The size the template sets, `null` when it runs at the size you ask for. */
  size: { cpu: number; memory_gb: number } | null;
  /** What it ships, e.g. `"python 3.12.16"`, when known. */
  tools: string[];
  /** `"credits"`: runs on your SandboxPlease balance; `"byok"`: on your own provider key. */
  usable_on: ("credits" | "byok")[];
  updated_at: string | null;
}

export interface ProviderTemplates {
  id: string;
  /** Any public container image (e.g. `python:3.12`) runs there too, beyond the listed templates. */
  any_image: boolean;
  /** Whether your own templates are listed: `"no_key"` means add your provider key in the dashboard. */
  yours: "listed" | "no_key" | "unsupported" | "unavailable";
}

export interface TemplateList {
  data: Template[];
  providers: ProviderTemplates[];
}

export interface ListTemplatesParams {
  /** Only this provider's templates, e.g. `"e2b"`. */
  provider?: string;
}

/** A copy of a sandbox to start new sandboxes from. Kept 7 days unless deleted sooner. */
export interface Snapshot {
  id: string;
  /** The sandbox it was taken from. */
  sandbox_id: string;
  provider: string;
  /** `"fork"` keeps memory and running processes, `"snapshot"` the filesystem only. */
  kind: "fork" | "snapshot";
  region: Region | null;
  size: { name: SizeName | "custom"; cpu: number; memory_gb: number };
  size_bytes: number | null;
  billing: "credits" | "byok";
  /** USD billed for its storage, charged once when it is deleted or expires. */
  storage_cost: number;
  status: "ready" | "expired" | "deleted";
  created_at: string;
  expires_at: string;
  deleted_at: string | null;
}

export interface KillAllParams {
  /** Only this provider's sandboxes, e.g. `"e2b"`. */
  provider?: string;
  /** Only the sandboxes started with this API key id. */
  key?: string;
  /** Only sandboxes started at least this many hours ago, 1 to 24. */
  olderThanHours?: number;
}

export interface KillAllResult {
  killed: number;
  /** Sandboxes the provider is still stopping: no longer billed, SandboxPlease retries every minute. */
  pending: number;
  killed_ids: string[];
  pending_ids: string[];
}

export interface ExecOptions {
  /** Working directory inside the sandbox. */
  cwd?: string;
  env?: Record<string, string>;
  /** Seconds before the command is killed. */
  timeout?: number;
  /** Native command fields for the sandbox's provider, e.g. `{ vercel: { sudo: true } }`. */
  execOptions?: ExecProviderOptions;
  /** Throw a `CommandError` when the command exits non-zero. */
  check?: boolean;
  /** Called with each stdout chunk as it streams in. */
  onStdout?: (data: string) => void;
  onStderr?: (data: string) => void;
}

export interface ExecResult {
  stdout: string;
  stderr: string;
  exitCode: number;
}

export interface FileEntry {
  name: string;
  path: string;
  type: "file" | "dir";
}

export interface CatalogProvider {
  id: string;
  name: string;
  description: string;
  website: string;
  features: Feature[];
  isolation: "microvm" | "gvisor" | "container";
  regions: string[];
  beta: boolean;
  /** Runs only on your own provider key, never on credits. */
  byok_only: boolean;
  max_lifetime_s: number;
  /** The cold start `sort: "latency"` ranks by, as `cold_start_basis` says; the same figure `quote()` returns. */
  cold_start_p50_ms: number | null;
  /** The 30-day tail; `null` when it sits below `cold_start_p50_ms`. */
  cold_start_p95_ms: number | null;
  /** `"benchmark"`: a standard sandbox's time to a first command; `"probes"`: the median of the day's probes. */
  cold_start_basis: "benchmark" | "probes" | null;
  uptime_30d: number | null;
  /** `price_per_hour` is `null` for a size that runs only on your own key. */
  sizes: { name: string; cpu: number; memory_gb: number; price_per_hour: number | null; byok_only?: boolean }[];
  /** How the provider rounds run time when it bills. */
  billed_per: { increment_s: number; minimum_s: number; boot: boolean };
  network: ProviderNetwork;
  /** Everything the provider can do, each with its source and when it was last checked. */
  capabilities: CatalogCapabilities;
  /** GPUs the `gpu` parameter attaches on this provider, empty when none. */
  gpus: CatalogGpu[];
  /** Whether a standard sandbox routes here for you (your key, or anonymous defaults without one). */
  access: CatalogAccess;
}

export interface CatalogAccess {
  status: "credits" | "own_key" | "byok_only" | "credits_paused" | "unavailable" | "hidden";
  /** Why it does not route on credits; `null` when it does. */
  message: string | null;
  unlock: QuoteUnlock | null;
}

export interface CatalogDevice {
  kind: DeviceKind;
  label: string;
  os: string;
  availability: "available" | "coming_soon";
  /** USD per started minute while attached, billed on credits even on your own provider key; `null` until priced. */
  price_per_minute: number | null;
}

/** This key's account balance and what is left of its credit limit. Limits are `null` when the key has none. */
export interface KeyInfo {
  name: string;
  balance_usd: number;
  credit_limit_usd: number | null;
  limit_remaining_usd: number | null;
  usage_usd: number;
  limit_reset: string | null;
}

/** `sandboxplease/base` on every provider: how it gets there, whether it runs there now, and its last verify. */
export interface BaseImage {
  image: string;
  version: string;
  expected_verify_output: string;
  providers: {
    id: string;
    name: string;
    /** `"template"` when the provider stores the image, `"bootstrap"` when it is installed at create. */
    via: string;
    available: boolean;
    /** Seconds a bootstrap adds to the cold start, `null` for templates. */
    bootstrap_s: number | null;
    verified_at: string | null;
    verify_output: string | null;
  }[];
}

export interface Catalog {
  providers: CatalogProvider[];
  devices: CatalogDevice[];
}
