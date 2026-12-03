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

/** A key `sandbox.devices.key()` presses. `"back"` exists on Android only. */
export type DeviceKey = "back" | "home" | "enter";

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
   * Cloud mobile devices attached to the sandbox, driven from inside it with onshore.sh's device tool. At most 3 per
   * sandbox (more throws `InvalidRequestError` with code `too_many_devices`) and 10 attached at once per workspace
   * (more throws `DeviceLimitError`, also on `resume()`); contact support for more. Only onshore.sh sandboxes take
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

/** What a live view shows: the whole desktop, only the browser window, or one of the sandbox's mobile devices. */
export type LiveViewKind = "desktop" | "browser" | "device";

export interface LiveViewParams {
  /**
   * `"desktop"` (the default), `"browser"`: only the browser window, or `"device"`: the phone or tablet `deviceId`
   * names. `"device"` is the default when `deviceId` is given.
   */
  kind?: LiveViewKind;
  /** The person watches without mouse, keyboard, tap or swipe. Default `false`. */
  viewOnly?: boolean;
  /** The id of a device attached to the sandbox, from `sbx.devices`: the link shows that device. */
  deviceId?: string;
}

/** What {@link Sandbox.liveView} returns: the link to give a person. */
export interface LiveViewLink {
  /** The page to give a person: it shows the live view. */
  url: string;
  kind: LiveViewKind;
  view_only: boolean;
  /** When the link stops opening new sessions, an ISO 8601 date. */
  expires_at: string;
  /** The device the link shows, when `kind` is `"device"`. */
  device?: { id: string; kind: DeviceKind };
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

export type BuildPlatform = "android" | "ios";

/**
 * `starting` waits for the builder, `syncing` sends the source to it. Ended: `succeeded`, `failed`, `cancelled`,
 * `timed_out` and `lost`.
 */
export type BuildStatus =
  | "starting"
  | "syncing"
  | "running"
  | "succeeded"
  | "failed"
  | "cancelled"
  | "timed_out"
  | "lost";

/** A compiler error the build reported. */
export interface BuildError {
  file: string;
  line: number | null;
  col: number | null;
  message: string;
}

/** An app build in a sandbox. Unknown fields are `null`. */
export interface Build {
  id: string;
  sandbox_id: string;
  platform: BuildPlatform;
  status: BuildStatus;
  created_at: string;
  started_at: string | null;
  ended_at: string | null;
  duration_s: number | null;
  /** Whether the builder reused the previous build of this sandbox. */
  incremental: boolean | null;
  exit_code: number | null;
  /** Id of the device the app was installed on, `null` when not installed. */
  installed_on: string | null;
  install_error: string | null;
  cancel_reason: string | null;
  error: string | null;
  /** Compiler errors, once the build ended. */
  errors?: BuildError[];
  /** The end of the build log, once the build ended. */
  log_tail?: string;
  /** Only on create: the secret-like files (`.env`, `*.pem`…) not sent to the builder. Send them with `include`. */
  excluded?: string[];
}

/** The cloud machine that builds one platform's apps for a sandbox, created by its first build. */
export interface Builder {
  id: string;
  platform: BuildPlatform;
  status: "starting" | "ready" | "released";
  created_at: string;
  released_at: string | null;
  /** USD per started minute: `building` in a minute where a build ran, `idle` otherwise. */
  price_per_minute: { building: number; idle: number };
  /** USD billed so far. */
  cost: number;
}

export interface BuildList {
  /** Newest first. */
  builds: Build[];
  /** Released builders stay listed. */
  builders: Builder[];
}

export interface AndroidBuildOptions {
  /** Gradle task, `"assembleDebug"` by default. */
  task?: string;
  module?: string;
}

/** iOS builds run for the simulator only. */
export interface IosBuildOptions {
  scheme?: string;
  workspace?: string;
  project?: string;
  /** `"Debug"` by default. */
  configuration?: string;
  /** The Expo app's folder, inside `path`. */
  expo_app_dir?: string;
}

export interface BuildCreateOptions {
  platform: BuildPlatform;
  /** The project folder inside the sandbox. */
  path: string;
  /**
   * `"auto"` (default) installs the app on the sandbox's device of that platform when it has exactly one, `"none"`
   * skips the install, a device id installs it on that device.
   */
  install?: "auto" | "none" | (string & {});
  /** Build from scratch instead of reusing the previous build. */
  clean?: boolean;
  /** Seconds before the build is stopped, 60 to 3600. Default 1800. */
  timeout?: number;
  /** Globs of files to send even if they look secret or `.gitignore` skips them. */
  include?: string[];
  /** Send the secret-like files too (`.env`, `*.pem`, `*.keystore`…). */
  includeSecrets?: boolean;
  /** Cancel the build running on this platform instead of failing with `build_busy`. */
  replace?: boolean;
  android?: AndroidBuildOptions;
  ios?: IosBuildOptions;
}

export interface BuildWaitOptions {
  /** Milliseconds to wait before throwing a `wait_timeout` error. The build keeps running. Default 45 minutes. */
  timeoutMs?: number;
  /** Milliseconds between two reads of the build. Default 3000. */
  intervalMs?: number;
}
