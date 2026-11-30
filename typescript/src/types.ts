import type { CapabilityRequirements, RequireName } from "./capabilities.js";
import type { ExecProviderOptions, ProviderOptions } from "./provider-options.js";
import type { DeviceKind, NetworkPolicy, Region, SizeName } from "./wire.js";

export type * from "./capabilities.js";
export type * from "./provider-options.js";
export type * from "./wire.js";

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

export interface GpuRequest {
  /** A model such as `"T4"`, `"L4"`, `"A100"`, `"H100"`, `"B200"`, or `"any"` (the default). */
  type?: string;
  /** 1 to 8, default 1. */
  count?: number;
  /** Only models with at least this much memory per GPU. */
  min_vram_gb?: number;
}

export interface DeviceRequest {
  kind: DeviceKind;
  /** Major OS version, e.g. `"15"` for Android or `"27"` for iOS. Latest when left out. */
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

export interface ListTemplatesParams {
  /** Only this provider's templates, e.g. `"e2b"`. */
  provider?: string;
}

export interface KillAllParams {
  /** Only this provider's sandboxes, e.g. `"e2b"`. */
  provider?: string;
  /** Only the sandboxes started with this API key id. */
  key?: string;
  /** Only sandboxes started at least this many hours ago, 1 to 24. */
  olderThanHours?: number;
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
