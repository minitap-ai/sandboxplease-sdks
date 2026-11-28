/**
 * Native create fields per provider, named as in each vendor's API. Only the entry for the provider the
 * router picks is sent; fields SandboxPlease sets itself (size, timeout, credentials) are refused.
 * Every vendor's fields: https://sandboxplease.com/docs/provider-options
 */
export interface ProviderOptions {
  e2b?: E2BOptions;
  daytona?: DaytonaOptions;
  modal?: ModalOptions;
  vercel?: VercelOptions;
  blaxel?: BlaxelOptions;
  sprites?: SpritesOptions;
  northflank?: NorthflankOptions;
  codesandbox?: CodeSandboxOptions;
  minisandbox?: E2BOptions;
  [provider: string]: Record<string, unknown> | undefined;
}

/** Native command fields for the sandbox's provider. Only Vercel takes any today. */
export interface ExecProviderOptions {
  vercel?: { sudo?: boolean; [field: string]: unknown };
  [provider: string]: Record<string, unknown> | undefined;
}

export interface CommonProviderOptions {
  /** Template or image for this provider, overriding the generic `template`. */
  template?: string;
  [field: string]: unknown;
}

/** E2B `POST /v2/sandboxes`. */
export interface E2BOptions extends CommonProviderOptions {
  autoPause?: boolean;
  autoResume?: { enabled: boolean };
  allow_internet_access?: boolean;
  metadata?: Record<string, string>;
  envVars?: Record<string, string>;
  network?: { allowPublicTraffic?: boolean; allowOut?: string[]; denyOut?: string[]; dnsServers?: string[] };
  volumeMounts?: { name: string; path: string }[];
}

/** Daytona `POST /sandboxes`. `disk_mib` needs your own Daytona key. */
export interface DaytonaOptions extends CommonProviderOptions {
  name?: string;
  labels?: Record<string, string>;
  region_id?: string;
  disk_mib?: number;
  secrets?: string[];
  ports?: { port: number; proto?: "tcp" | "udp" }[];
  volumes?: { volume: string; mount_path: string; subpath?: string; read_only?: boolean }[];
  network_policy?: { block_all?: boolean; allow_domains?: string[]; allow_cidrs?: string[] };
  lifecycle_policy?: { idle_expiry_seconds?: number; on_idle_timeout?: "stop" | "pause" | "delete" };
}

/** Modal `SandboxCreateParams`. For GPUs use the `gpu` create parameter. */
export interface ModalOptions extends CommonProviderOptions {
  /** Mount path → name of a Modal Volume. */
  volumes?: Record<string, string>;
  regions?: string[];
  cloud?: string;
  workdir?: string;
  idleTimeoutMs?: number;
  blockNetwork?: boolean;
  cidrAllowlist?: string[];
  encryptedPorts?: number[];
  unencryptedPorts?: number[];
  h2Ports?: number[];
}

/** Vercel `POST /v3/sandboxes`. */
export interface VercelOptions extends CommonProviderOptions {
  source?:
    | { type: "git"; url: string; depth?: number; revision?: string; username?: string; password?: string }
    | { type: "tarball"; url: string }
    | { type: "snapshot"; snapshotId: string };
  ports?: number[];
  region?: string;
  networkPolicy?: {
    mode?: "allow-all" | "deny-all" | "custom" | "default-allow" | "default-deny";
    allowedDomains?: string[];
    allowedCIDRs?: string[];
    deniedCIDRs?: string[];
  };
}

/** Blaxel `POST /v0/sandboxes`. */
export interface BlaxelOptions extends CommonProviderOptions {
  metadata?: { labels?: Record<string, string>; displayName?: string };
  spec?: {
    region?: string;
    runtime?: { ports?: { name?: string; target: number; protocol?: "HTTP" | "TCP" | "UDP" | "TLS" }[] };
    volumes?: { name: string; mountPath: string; readOnly?: boolean }[];
    [field: string]: unknown;
  };
}

/** Sprites `POST /v1/sprites`. */
export interface SpritesOptions extends CommonProviderOptions {
  url_settings?: { auth?: "sprite" | "public" };
}

/** Northflank `POST /v1/projects/:project/services/deployment`. */
export interface NorthflankOptions extends CommonProviderOptions {
  description?: string;
  tags?: string[];
  ports?: { name: string; internalPort: number; public?: boolean; protocol: "HTTP" | "HTTP/2" | "TCP" | "UDP" }[];
  deployment?: { storage?: { ephemeralStorage?: { storageSize: number }; shmSize?: number }; [field: string]: unknown };
}

/** CodeSandbox fork request; `start` goes to the VM start request. */
export interface CodeSandboxOptions extends CommonProviderOptions {
  description?: string;
  start?: { ipcountry?: string; [field: string]: unknown };
}
