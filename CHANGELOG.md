# Changelog

Both SDKs ship together under one version, tagged `v<x.y.z>`. Every user-facing change adds a line under
`## Unreleased`, starting with `TypeScript:`, `Python:` or nothing when it applies to both. The release moves them under
the new version.

## Unreleased

- Python: OpenAI Agents SDK sandbox client in `sandboxplease.openai_agents`
  (`SandboxPleaseSandboxClient`, `SandboxPleaseSandboxClientOptions`). Install with
  `pip install 'sandboxplease[openai-agents]'`. `provider` is optional: when it is empty the router picks the
  provider. The example `examples/openai_agents_sandbox_runner.py` runs the same agent on E2B and on Daytona.
- Sandbox create waits up to 120 s by default (was 60 s), above the API's 100 s create budget, so a create that
  falls back to another provider no longer times out on the client. Other calls keep 60 s.

## 0.6.0 (2026-12-08)

- TypeScript: `Sandboxes`, `Files`, `Ports`, `Snapshots`, `Templates`, `Builds` and `Devices` are exported at
  runtime, as their type declarations already said. In 0.5.0 they type-checked but were `undefined` when imported.
- Capability types follow the API catalog: updated values and descriptions.
- Python: `sandbox.expires_at` is now `str | None`: `None` when the sandbox runs until killed.
- Capability types follow the API catalog: new `live_view`, `app_builds`.
- Capability types follow the API catalog: updated values and descriptions.
- App builds: `sandbox.builds.create()` builds an Android or iOS app from a folder in an onshore.sh sandbox and
  installs it on its device; `get`, `list` (builds and builders with their price and cost), `logs`, `cancel` and
  `wait`, which polls until the build ended and throws `wait_timeout` without cancelling it. `feature_not_supported`
  is an `InvalidRequestError`.
- `sandbox.devices` drives a device live: `screenshot(id)` returns the screen as PNG bytes, and `tap`, `swipe`, `type`
  and `key` send one input each. It is still an array (TypeScript) or a list (Python) of the attached devices. While
  a device boots, each call waits up to `deviceBootTimeout` / `device_boot_timeout` (60 s) before raising
  `device_booting`.
- Live view: `sandbox.liveView({ kind, viewOnly })` / `sandbox.live_view(kind=..., view_only=...)` returns a link a
  person opens in their web browser to watch and control the sandbox's desktop, or only its browser, for an hour.
- Live view of a mobile device: `sandbox.liveView({ deviceId })` / `sandbox.live_view(device_id=...)` returns a link
  that shows one of the sandbox's devices; the person taps, swipes and types on it unless view-only. `kind` takes
  `"device"` and defaults to it when a device id is given. Python: `live_view()` without `kind` sends `"desktop"` as
  before. `LiveViewLink` is now generated from the API's OpenAPI spec.
- Catalog providers carry `docs_url`, `pricing_url` and `status_page` links.
- miniSandbox is now called onshore.sh; the provider id stays `minisandbox` (`onshore` is accepted as an alias by
  the API).

## 0.5.0 (2026-12-02)

- Capability types follow the API catalog: updated values and descriptions.

## 0.4.0 (2026-12-02)

- A 409 other than `sandbox_ended` (`device_booting`, `byok_key_missing`, `feature_not_live`…) no longer throws
  `SandboxEndedError`: the sandbox is still there. Branch on `code`.
- An error during `exec` carries the API's `code`, `hint` and request id; a failure on SandboxPlease's side is no
  longer reported as a `ProviderError`.
- `RateLimitError.retryAfter` / `retry_after`: the seconds the API asks you to wait, when it says.
- MCP over stdio: a refused call shows the error code, the hint, the upgrade link and the request id, and passes the
  whole API error as `data`.
- New error: `UpgradeRequiredError` (`upgrade_required`, HTTP 402). A new account runs a 5-minute free try without a
  card; a call beyond it is refused with `upgradeUrl` / `upgrade_url` (where a human adds a card) and `freeSecondsLeft` /
  `free_seconds_left`. It is still an `InsufficientCreditsError`.
- Response types follow the API's OpenAPI spec (`/v1/openapi.json`).
- Response types are generated from the API's OpenAPI spec (`/v1/openapi.json`) and list every field the API returns.
  Python: `SandboxInfo` and `Catalog` are typed dicts instead of `dict[str, Any]`. `ProviderNetwork.internet` can be
  `"developer"`, and `BaseImage` providers say what `differs` from sandboxplease/base.
- `sp.templates.list({ provider })` / `sp.templates.list(provider=...)` lists the templates each provider takes:
  sandboxplease/base, the provider's public templates, and with your own provider key the ones your account built.
- Each template's `price` and each quote candidate's `template` say what a template costs: it is billed at the size it
  really runs at, at the provider's list price, GPU included; an unpriced one runs only on your own key
  (`template_price_unknown`). The READMEs explain it under "Templates and their price".

## 0.1.0 (2026-11-28)

- SDK configuration uses `SANDBOXPLEASE_API_KEY` and `SANDBOXPLEASE_BASE_URL`.
- `idleTimeout` / `idle_timeout` on create and quote kills a sandbox after that many seconds without a call on it, read
  back as `sandbox.idleTimeout` / `idle_timeout`. `sandbox.network` says the network policy the provider enforces.
- `killAll({ olderThanHours })` / `kill_all(older_than_hours=...)` kills only sandboxes started at least that many
  hours ago (1 to 24).
- `sp.key()` reads this key's balance and what is left of its credit limit (`GET /v1/key`); `sp.baseImage()` /
  `sp.base_image()` lists `sandboxplease/base` on every provider (`GET /v1/catalog/base-image`).
- `Fallback.message` says what happened to the first provider in a sentence, and `FallbackReason` lists all 24 reasons
  the API sends (`no_capacity`, `timeout`, `byok_only`...). `Attempt.reason` says why a provider failed.
  `billed_per.boot` is `false` when a provider does not bill its start-up time.
- New errors: `KeyLimitError` (`key_limit_reached`, the key's credit limit or daily cap, with `.rule`; still an
  `InsufficientCreditsError`), `SandboxPausedError` (`sandbox_paused`, was `SandboxEndedError`: resume and retry) and
  `PermissionDeniedError` (every 403 that is not a key policy, e.g. `new_account_limit`).
- TypeScript: `size` takes a provider's own size name, `SandboxInfo.size.name` is the name asked for, and the create
  response's `skipped` is typed. `CatalogProvider.sizes[].price_per_hour` is `null` for a size that runs only on your
  own key (`byok_only`), and `CatalogProvider.billed_per` says how the provider rounds run time.
- Python: `Sandbox.cost`, `expires_at` and `end_reason`.

- `quote()` applies your own limits: `limits` lists each account, workspace or key limit that refuses the create
  (`refuses`, with the error `code` create would get) or shortens the sandbox, each with `message` and how to `lift`
  it, and every candidate says its `lifetime_s`. A `require` naming GPUs routes like `gpu`, on real GPU offers.
  TypeScript: `CatalogProvider.access` says whether a standard sandbox routes there for you (`credits`, `own_key`,
  `byok_only`, `credits_paused`, `unavailable` or `hidden`), with `message` and `unlock`; `cold_start_p50_ms` is the
  figure latency routing ranks by, with `cold_start_basis` (`"benchmark"` or `"probes"`).
- `quote()` (`sp.quote(params)`): what `sandboxes.create()` with the same params would run and cost, without starting
  anything. `candidates` in the order create tries them, each with the size it really serves, `price_per_hour`
  (`compute`, `gpu`, `devices`, `total`), `billing`, `billed_per`, `estimate` for `duration` and `cold_start_p50_ms`;
  `skipped` the others with `message` and `unlock` (what makes one usable).
- Mobile devices are limited to 3 per sandbox (was 6; more fails with `InvalidRequestError`, code `too_many_devices`)
  and 10 attached at once per workspace: a create or `resume()` past it fails with the new `DeviceLimitError` (a
  `RateLimitError`; `limit`, `inUse` / `in_use`, `requested`). Contact support for more.
- Modal runs only on your own Modal key: GPUs and sandboxes on credits route elsewhere, and a create pinned to Modal
  without your key fails with `byok_only` in `skipped`. TypeScript: `CatalogProvider.byok_only` says which providers
  run only on your own key, and `CatalogGpu.bundled` the vCPUs and memory an offer brings per GPU.
- Capability types follow the API catalog: `internet` takes `"developer"` (package and container registries, GitHub,
  Ubuntu, nodejs.org and the Playwright CDN), ranked between `"open"` and `"registries"`.
- Pausing a sandbox with mobile devices works: the pause releases its devices and stops their billing, and `resume()`
  boots new devices of the same kinds (new ids). While paused, `sandbox.devices` lists the kinds without `id`, so
  `Device.id` is now optional. Devices are driven inside the sandbox with miniSandbox's device tool.
- Capability types follow the API catalog: new `volume_max_gb`, `secret_store`, `max_upload_mb`, `git_helpers`, `ipv6`, `custom_domains`, `code_interpreter`, `data_retention_days`, `self_hosted`, `max_exec_timeout_s`, `log_streaming`, `uptime_sla`, `support`, `billing_granularity`, `billing_minimum_s`, `storage_price`, `egress_price`, `spot`, `free_tier`.
- `gpu` on create attaches GPUs: `{ type: "H100", count: 2, min_vram_gb: 80 }` (typed `GpuRequest`). The sandbox runs
  on the cheapest provider offering them, billed on credits at the list price per GPU-hour, and `sandbox.gpu` says
  what it got (`Gpu`). TypeScript: `CatalogProvider.gpus` (`CatalogGpu`) lists each offer and its price. Modal's
  native `gpu` provider option is replaced by it. New capabilities `gpu_count` and `gpu_vram_gb`.
- Mobile devices only run with miniSandbox sandboxes: a create with `devices` routes to `minisandbox` (other providers
  are skipped with `devices_unsupported`) and naming another provider fails with `InvalidRequestError`.
- `provider.require` takes every capability of the catalog, by name (`["pause", "gpu"]`) or with values and minimums
  (`{ gpu: "H100", vcpu: 8, arch: "arm64" }`), typed `CapabilityRequirements` and `RequireName`; the array form keeps
  working. A skipped provider's reason names what it misses (`does not support vcpu>=8`). TypeScript:
  `CatalogProvider.capabilities` (`CatalogCapabilities`) gives each capability's value, source, how it was verified and
  when. The types are generated from the API by `scripts/gen_capabilities.py`.
- Snapshots and parallel copies: `sandbox.snapshot()` returns a `Snapshot`, and `sandboxes.create` takes
  `fromSnapshot` / `from_snapshot` to start from it and `count` (1 to 20) to start that many at once, returned as a
  list, all or none. Copies run on the snapshot's provider, size and region; `sandbox.fromSnapshot` /
  `from_snapshot` names the snapshot. `sp.snapshots.list()`, `get(id)` and `delete(id)` manage them; a snapshot
  expires after 7 days. An expired snapshot raises `NotFoundError` (`snapshot_expired`). The `"snapshots"` feature
  is replaced by `"fork"` (memory and running processes kept) and `"snapshot"` (filesystem only).
- `sp.sandboxes.killAll()` / `sp.sandboxes.kill_all()` kills every running or paused sandbox the key reaches in one
  call, optionally only on one `provider` or for one API `key` id, for when an agent lost track of its sandboxes.
  Returns `killed`, `pending` (still stopping on the provider, no longer billed) and their ids, typed `KillAllResult`.
- `network` on create locks a sandbox's network down: `"deny-all"` or `{ allow: ["pypi.org", "*.github.com"] }`
  (domains, IPs, CIDR ranges), typed `NetworkPolicy`. Only providers that enforce it are used; the others are skipped
  with `network_policy_unsupported`. `require` accepts `"internet"` and `"registries"` (measured daily, skipped with
  `no_internet`). TypeScript: `CatalogProvider.network` (`ProviderNetwork`) says what each provider reaches and enforces.
- Mobile device prices: `catalog()` lists every device kind with its `price_per_minute` (typed `CatalogDevice`,
  `null`/`None` while coming soon), and a sandbox reads `devicePricePerMinute` / `device_price_per_minute` plus
  `device_cost` in its info. Devices bill per started minute on credits, even on your own provider key.
- Device kinds `ipad`, `apple_watch` and `iphone_duo`, and the coming-soon `android_physical`, `android_tv` and
  `iphone_physical` (renamed from `iphone`). `DeviceRequest` drops `model`: the kind picks the device.
  `FeatureNotLiveError` names the coming-soon kinds asked for (`comingSoon` / `coming_soon`).

- `devices` on create attaches cloud mobile devices (Android phone or tablet, iOS simulator, physical iPhone) to the
  sandbox, read back as `sandbox.devices`. `FeatureNotLiveError` names the gated `feature` while mobile devices are in
  private beta.
- `sandbox.fallback` says which provider the router left and why (`{ from, reason }`, `null`/`None` when the first
  choice served the sandbox), typed as `Fallback`.
- TypeScript: logging or inspecting a client no longer prints the API key.
- First release of the TypeScript and Python clients.
- TypeScript: the `Files`, `Ports`, `Sandboxes` and `CommonProviderOptions` types are exported, so helpers taking
  `sbx.files` or `sp.sandboxes` can be typed.
- `KeyPolicyError` is raised when the API key's policy refuses a call (`policy_violation`) or the key is disabled
  (`key_disabled`), with the refusing `rule`; `RateLimitError` also carries `rule` when a key policy limit refused it.
