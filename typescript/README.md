[![SandboxPlease: one API for every agent sandbox](https://raw.githubusercontent.com/minitap-ai/sandboxplease-sdks/main/.github/assets/banner.webp)](https://sandboxplease.com)

# sandboxplease (TypeScript)

One API key, every agent sandbox provider: E2B, Daytona, Modal, Vercel Sandbox and more, with routing and
fallbacks, at exactly the provider's list price. Zero dependencies, fully typed, ESM and CommonJS, Node 20+ and Bun.

[Docs](https://sandboxplease.com/docs) · [API reference](https://sandboxplease.com/docs/api-reference) · [Providers](https://sandboxplease.com/sandboxes) · [Examples](https://github.com/minitap-ai/sandboxplease-sdks/tree/main/examples) · [Changelog](https://github.com/minitap-ai/sandboxplease-sdks/blob/main/CHANGELOG.md)

Install the released SDK from npm. To build from a checkout, follow the [source setup instructions](https://github.com/minitap-ai/sandboxplease-sdks/blob/main/CONTRIBUTING.md).

```bash
npm install sandboxplease
export SANDBOXPLEASE_API_KEY=sp-v1-...   # https://sandboxplease.com/settings/keys
```

```ts
// index.mjs, run with `node index.mjs`
import { SandboxPlease } from "sandboxplease";

const sp = new SandboxPlease();
await using sbx = await sp.sandboxes.create();
const { stdout } = await sbx.exec("python3 -c 'print(1 + 1)'", { check: true });
console.log(`${sbx.provider} says ${stdout}`);
```

The sandbox is killed when the `await using` scope exits (or call `sbx.kill()`).

The quickstart requires SandboxPlease API access and an enabled provider.

## Pick by capability

`require` keeps only the providers that have every capability, by name or by value
([every capability](https://sandboxplease.com/docs/capabilities)):

```ts
await using gpuBox = await sp.sandboxes.create({ provider: { require: { gpu: "any", vcpu: 8, pause: true } } });
```

## More

```ts
const sbx = await sp.sandboxes.create({
  sandbox: "e2b/standard",
  provider: { order: ["e2b", "daytona"], require: ["ports"], region: "eu" },
  timeout: 600,
  idleTimeout: 300, // killed after 5 minutes without a call
  network: { allow: ["pypi.org", "*.github.com"] },
});
sbx.provider; // "e2b"
sbx.region; // "eu"
sbx.size; // { name: "standard", cpu: 2, memoryGb: 4 }
sbx.pricePerHour; // 0.1656, USD per hour: the provider's list price, billed per second, no markup
sbx.coldStartMs; // 412
sbx.fallback; // null, or { from: "e2b", reason: "plan_limit", message: "..." } when another provider took over
if (sbx.fallback) console.log(`${sbx.fallback.message} Running on ${sbx.provider}.`);
await sbx.exec("npm test", { onStdout: (d) => process.stdout.write(d), onStderr: (d) => process.stderr.write(d) });
await sbx.files.write("/app/index.js", "console.log(1)");
await sbx.files.read("/app/index.js");
await sbx.files.list("/app");
await sbx.ports.url(3000);
await sbx.pause();
await sbx.resume();
await sbx.kill();

await sp.sandboxes.list();
await sp.sandboxes.killAll(); // every sandbox this key reaches, when your agent lost track
await sp.sandboxes.killAll({ olderThanHours: 6 }); // only the ones started 6+ hours ago
await sp.sandboxes.get(sbx.id);
await sp.catalog();
await sp.baseImage(); // sandboxplease/base, the default image, on every provider
await sp.key(); // { balance_usd, credit_limit_usd, limit_remaining_usd, ... }: check before a long job
await sp.quote({ gpu: { type: "A100" }, duration: 3600 }); // what create would run and cost, nothing started
```

`quote` takes the params of `sandboxes.create()` and returns the providers create would try, in order, each with the
vCPUs and memory it really serves and its price per hour (`compute`, `gpu`, `devices`, `total`), plus the providers
left out and why. Quote before an expensive sandbox and tell the person the price.

`exec` resolves to `{ stdout, stderr, exitCode }`; a non-zero exit is returned unless you pass `check: true`,
which throws `CommandError` with the tail of stderr.

## Templates and their price

```ts
const { data } = await sp.templates.list({ provider: "e2b" });
for (const t of data) console.log(t.name, t.price.summary); // "$0.1656/hr at its size, 2 vCPU · 4 GB, billed per second."
const { candidates } = await sp.quote({ sandbox: "e2b", template: "code-interpreter-v1" });
console.log(candidates[0]?.template?.price_per_hour);
```

A template is billed at the size it really runs at, at the provider's list price with no markup, in the provider's own
billing increments (per second on most). A template that sets its own vCPU and memory costs that size whatever size
you ask, and a GPU template costs its GPU too. Every template in `templates.list()` carries its `price`, and `quote()`
with the same template returns what the create will cost before you start it. A template whose price is still unknown
runs only on your own provider key: on credits it is skipped with `template_price_unknown`.

## Provider options

Pass a provider's own create fields; only the picked provider's entry is sent, so one call can carry options for every fallback. `providerSandboxId` is the id to hand to the vendor's SDK.

```ts
const sbx = await sp.sandboxes.create({
  provider: { order: ["e2b", "modal"] },
  providerOptions: {
    e2b: { template: "my-python-template", metadata: { team: "ml" } },
    modal: { encryptedPorts: [8080] },
  },
});
console.log(sbx.provider, sbx.providerSandboxId, sbx.providerMetadata);
```

Every provider's fields: https://sandboxplease.com/docs/provider-options

## Snapshots and parallel copies

Set a sandbox up once, snapshot it, then start copies of it to run work in parallel. Needs a provider with the `fork`
(memory and running processes kept) or `snapshot` (filesystem only) feature.

```ts
const base = await sp.sandboxes.create({ provider: { require: ["snapshot"] } });
await base.exec("pip install pytest", { check: true });
const snap = await base.snapshot();
const copies = await sp.sandboxes.create({ fromSnapshot: snap.id, count: 5 });
const results = await Promise.all(copies.map((sbx, i) => sbx.exec(`pytest tests/shard_${i}`)));
await Promise.all([base, ...copies].map((sbx) => sbx.kill()));
await sp.snapshots.delete(snap.id);
```

Copies run on the snapshot's provider, size and region, with no fallback. `sp.snapshots.list()` and
`sp.snapshots.get(id)` read them back; a snapshot expires after 7 days.

## Live view

Let a person watch and take over the sandbox's desktop (a sign-in, a CAPTCHA, a visual check): get a link and give it
to them. It opens in their web browser for an hour, with no key in it; anyone with it sees the screen, so send it only
to that person. `viewOnly: true` lets them watch without control, `kind: "browser"` shows only the browser, and
`deviceId` shows one of the sandbox's [mobile devices](#mobile-devices). The desktop and the browser need a sandbox
with a desktop: create it with `provider: { require: ["live_view"] }`, or with the desktop template the catalog names
for its provider.

```ts
await using sbx = await sp.sandboxes.create({ sandbox: "e2b", template: "desktop" });
const { url, expires_at } = await sbx.liveView();
console.log(`Open ${url} to watch and control the sandbox (until ${expires_at})`);
```

Guide: https://sandboxplease.com/docs/live-view

## Mobile devices

Attach cloud devices to a Minitap Machines sandbox (the only provider that takes them). Your agent drives them from inside
the sandbox with Minitap Machines' device tool, documented by Minitap Machines. Kinds: `android_phone`, `android_tablet`, `ios_simulator` (an iPhone), `ipad`, `apple_watch` and
`iphone_duo` (a foldable iPhone). Coming soon: `android_physical`, `android_tv` and `iphone_physical`; asking for one
raises `FeatureNotLiveError` and records your interest.

```ts
await using sbx = await sp.sandboxes.create({ devices: [{ kind: "android_phone", os_version: "15" }] });
console.log(sbx.provider, sbx.devices); // minisandbox [{ id, kind: "android_phone", os_version: "15" }]
```

`sbx.devices` is still an array of the attached devices, and it also drives one from your own code: take a
screenshot (PNG bytes), then tap, swipe, type or press a key. Coordinates are pixels of the screenshot.

```ts
await using sbx = await sp.sandboxes.create({ devices: [{ kind: "android_phone" }] });
const phone = sbx.devices[0]?.id; // absent while the sandbox is paused
if (phone) {
  const png = await sbx.devices.screenshot(phone); // Uint8Array, e.g. for fs.writeFile("screen.png", png)
  await sbx.devices.tap(phone, 540, 1200);
  await sbx.devices.swipe(phone, 540, 1800, 540, 400);
  await sbx.devices.type(phone, "hello"); // 1 to 1000 characters
  await sbx.devices.key(phone, "enter"); // "back" (Android only), "home" or "enter"
}
```

To hand a device to a person instead, get a live view link for it: they see the phone or tablet in their web browser
and tap, swipe and type on it, unless `viewOnly: true`. The link works for an hour, like any [live view](#live-view).

```ts
await using sbx = await sp.sandboxes.create({ devices: [{ kind: "android_phone" }] });
const phone = sbx.devices[0]?.id;
if (phone) {
  const { url } = await sbx.liveView({ deviceId: phone });
  console.log(`Open ${url} to use the phone`);
}
```

A device answers once it has booted: until then each call retries for up to `deviceBootTimeout` (60 s by default),
then throws the API's error with code `device_booting`. Inputs are not retried on other errors, so a tap never lands
twice.

Asking for a coming-soon kind throws `FeatureNotLiveError` and records your interest. Pausing
the sandbox releases its devices and stops their billing; resuming boots new devices of the same kinds, so reinstall
the app after a resume. Guide: https://sandboxplease.com/docs/mobile-devices

Limits: at most 3 devices per sandbox (more throws `InvalidRequestError` with code `too_many_devices`) and 10 attached
at once per workspace, across its running sandboxes (a create or resume past it throws `DeviceLimitError`, with
`inUse`). Need more? Contact support at support@sandboxplease.com.

Each device bills per started minute while attached, on credits even when the sandbox runs on your own provider key,
and a create holds its first 10 minutes. `catalog()` lists every kind with its `price_per_minute` (`null` while a
kind is coming soon); `sbx.devicePricePerMinute` is what its devices cost per minute together.

```ts
const { devices } = await sp.catalog();
const phone = devices.find((d) => d.kind === "android_phone");
console.log(`${phone?.label}: $${phone?.price_per_minute}/min`);
```

## App builds

A Minitap Machines sandbox builds an Android or iOS app from a project folder inside it and installs it on the sandbox's
device. A sandbox with devices runs there; without devices, create it with `sandbox: "minisandbox"`. Other providers
throw `InvalidRequestError` with code `feature_not_supported`.

```ts
await using sbx = await sp.sandboxes.create({ devices: [{ kind: "android_phone" }] });
const started = await sbx.builds.create({ platform: "android", path: "/home/user/app" });
console.log(started.excluded); // secret-like files not sent to the builder, e.g. [".env"]
const build = await sbx.builds.wait(started.id, { timeoutMs: 30 * 60_000 });
if (build.status === "succeeded") console.log(`Installed on ${build.installed_on} in ${build.duration_s}s`);
else console.log(build.errors, await sbx.builds.logs(build.id));
```

`android: { task, module }` and `ios: { scheme, workspace, project, configuration, expo_app_dir }` pick what to build
(`assembleDebug` and `Debug` by default; iOS builds run on the simulator). `install: "none"` skips the install, a
device id picks the device. A second build on the same platform throws `build_busy` while one runs: pass
`replace: true` to cancel the first. `wait()` reads the build every 3 seconds and throws `wait_timeout` when its
timeout passes, leaving the build running; `sbx.builds.cancel(id)` stops it.

The first build of a platform starts a builder, billed per started minute on credits at Minitap Machines' list price, a
higher price in a minute where a build ran than when idle, until 10 minutes without a build. `sbx.builds.list()`
returns the builds and the builders with their `price_per_minute` and `cost`. On your own Minitap Machines key, Minitap Machines
bills the builder to your account and SandboxPlease bills nothing for it. Guide: https://sandboxplease.com/docs/builds

## Errors

Every error extends `SandboxPleaseError` and prints what to do next:

```text
InsufficientCreditsError: [insufficient_credits] Balance $0.00 is too low to start this sandbox
  hint: Add credits at https://sandboxplease.com/settings/credits or use your own provider key (BYOK) at https://sandboxplease.com/settings/byok.
  docs: https://sandboxplease.com/docs/errors#insufficient_credits
  request: req_6aa641ea3ed59a24cb563a01
```

Branch on `err.code` or the class: `InsufficientCreditsError` (`.balance`), `UpgradeRequiredError` (`upgrade_required`: the free try, no card, does not cover the call; `.upgradeUrl`, `.freeSecondsLeft`; still an
`InsufficientCreditsError`), `KeyLimitError` (the key's credit limit or
daily cap, `.rule`), `NoEligibleProviderError` (`.skipped`), `ProviderError` (`.attempts`), `KeyPolicyError` (`.rule`,
the key policy rule that refused the call), `PermissionDeniedError` (a new account's limits, a suspended account),
`InvalidRequestError`, `NotFoundError`, `SandboxEndedError`, `SandboxPausedError`, `AuthenticationError`,
`RateLimitError` (`.rule` when a key policy limit refused it), `DeviceLimitError`, `ConnectionError`, `CommandError`,
`FeatureNotLiveError` (`.feature`). `err.hint`, `err.docsURL` and `err.requestId` are there too.

## Configuration

```ts
new SandboxPlease({
  apiKey: "sp-v1-...", // default: SANDBOXPLEASE_API_KEY
  baseURL: "https://api.sandboxplease.com", // default: SANDBOXPLEASE_BASE_URL, then this
  timeout: 60_000, // ms per request
  maxRetries: 2, // on 429, 5xx and network errors, with exponential backoff
  deviceBootTimeout: 60_000, // ms sbx.devices calls wait for a device still booting
});
```

Reads, kills, file writes and `sandboxes.create` are retried; `create` sends an `Idempotency-Key`, so a retry never
starts a second sandbox. `exec`, `pause`, `resume`, `snapshot` and device inputs are not retried.

## Development

```bash
pnpm install
pnpm lint && pnpm typecheck && pnpm test && pnpm build
```

End-to-end tests and the rest: [CONTRIBUTING.md](https://github.com/minitap-ai/sandboxplease-sdks/blob/main/CONTRIBUTING.md).

## License

MIT
