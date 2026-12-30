[![SandboxPlease: one API for every agent sandbox](https://raw.githubusercontent.com/minitap-ai/sandboxplease-sdks/main/.github/assets/banner.webp)](https://sandboxplease.com)

# sandboxplease (Python)

One API key, every agent sandbox provider: E2B, Daytona, Modal, Vercel Sandbox and more, with routing and
fallbacks, at exactly the provider's list price. Sync and async, fully typed, Python 3.10+.

[Docs](https://sandboxplease.com/docs) · [API reference](https://sandboxplease.com/docs/api-reference) · [Providers](https://sandboxplease.com/sandboxes) · [Examples](https://github.com/minitap-ai/sandboxplease-sdks/tree/main/examples) · [Changelog](https://github.com/minitap-ai/sandboxplease-sdks/blob/main/CHANGELOG.md)

Install the released SDK from PyPI. To build from a checkout, follow the [source setup instructions](https://github.com/minitap-ai/sandboxplease-sdks/blob/main/CONTRIBUTING.md).

```bash
pip install sandboxplease
export SANDBOXPLEASE_API_KEY=sp-v1-...   # https://sandboxplease.com/settings/keys
```

```python
from sandboxplease import SandboxPlease

with SandboxPlease() as sp, sp.sandboxes.create() as sbx:
    out = sbx.exec("python3 -c 'print(1 + 1)'", check=True)
    print(f"{sbx.provider} says {out.stdout}")
```

The sandbox is killed when the `with` block exits.

The quickstart requires SandboxPlease API access and an enabled provider.

## OpenAI Agents SDK

`sandboxplease[openai-agents]` is a sandbox client for the [OpenAI Agents SDK](https://github.com/openai/openai-agents-python). The agent, manifest and shell capability stay the same when the provider changes. Leave `provider` empty and the router picks one.

```bash
pip install 'sandboxplease[openai-agents]'
```

```python
from agents.run import RunConfig
from agents.sandbox import Manifest, SandboxAgent, SandboxRunConfig
from agents.sandbox.capabilities import Shell
from agents.sandbox.entries import File

from sandboxplease.openai_agents import SandboxPleaseSandboxClient, SandboxPleaseSandboxClientOptions

agent = SandboxAgent(
    name="Sandbox assistant",
    instructions="Use the shell to inspect the workspace, then answer.",
    default_manifest=Manifest(entries={"README.md": File(content=b"Hello\n")}),
    capabilities=[Shell()],
)
run_config = RunConfig(
    sandbox=SandboxRunConfig(
        client=SandboxPleaseSandboxClient(),
        options=SandboxPleaseSandboxClientOptions(provider="e2b"),
    ),
)
```

`SandboxPleaseSandboxClient()` reads `SANDBOXPLEASE_API_KEY`. Options also take `size`, `timeout`, `idle_timeout`, `template`, `network`, `exposed_ports`, and the router fields `order`, `only`, `ignore`, `require`, `sort`, `region` and `allow_fallbacks`. Unknown fields are rejected before a sandbox is created. A full run of the same agent on E2B and then Daytona is `examples/openai_agents_sandbox_runner.py`.

## Pick by capability

`require` keeps only the providers that have every capability, by name or by value
([every capability](https://sandboxplease.com/docs/capabilities)):

```python
with sp.sandboxes.create(provider={"require": {"gpu": "any", "vcpu": 8, "pause": True}}) as gpu_box:
    gpu_box.exec("nvidia-smi")
```

## More

```python
sbx = sp.sandboxes.create(
    "e2b/standard",
    provider={"order": ["e2b", "daytona"], "require": ["ports"], "region": "eu"},
    timeout=600,
    idle_timeout=300,  # killed after 5 minutes without a call
    network={"allow": ["pypi.org", "*.github.com"]},
)
sbx.provider  # "e2b"
sbx.region  # "eu"
sbx.size  # {"name": "standard", "cpu": 2, "memory_gb": 4}
sbx.price_per_hour  # 0.1656, USD per hour: the provider's list price, billed per second, no markup
sbx.cold_start_ms  # 412
sbx.fallback  # None, or {"from": "e2b", "reason": "plan_limit", "message": "..."} when another provider took over
if sbx.fallback:
    print(f"{sbx.fallback['message']} Running on {sbx.provider}.")
sbx.exec("npm test", on_stdout=print, on_stderr=print)  # streamed as it runs
sbx.files.write("/app/main.py", "print(1)")
sbx.files.read("/app/main.py")
sbx.files.list("/app")
sbx.ports.url(3000)
sbx.pause()
sbx.resume()
sbx.kill()

sp.sandboxes.list()
sp.sandboxes.kill_all()  # every sandbox this key reaches, when your agent lost track
sp.sandboxes.kill_all(older_than_hours=6)  # only the ones started 6+ hours ago
sp.sandboxes.get(sbx.id)
sp.catalog()
sp.base_image()  # sandboxplease/base, the default image, on every provider
sp.key()  # {"balance_usd": ..., "credit_limit_usd": ..., "limit_remaining_usd": ...}: check before a long job
sp.quote(gpu={"type": "A100"}, duration=3600)  # what create would run and cost, nothing started
```

`quote` takes the arguments of `sandboxes.create()` and returns the providers create would try, in order, each with the
vCPUs and memory it really serves and its price per hour (`compute`, `gpu`, `devices`, `total`), plus the providers
left out and why. Quote before an expensive sandbox and tell the person the price.

Async: `AsyncSandboxPlease` has the same surface with `await` and `async with`.

`exec` returns an `ExecResult` (`stdout`, `stderr`, `exit_code`); a non-zero exit is returned unless you pass
`check=True`, which raises `CommandError` with the tail of stderr.

## Templates and their price

```python
for t in sp.templates.list(provider="e2b")["data"]:
    print(t["name"], t["price"]["summary"])  # "$0.1656/hr at its size, 2 vCPU · 4 GB, billed per second."
quote = sp.quote(sandbox="e2b", template="code-interpreter-v1")
template = quote["candidates"][0]["template"]  # None when the quote names no template
if template:
    print(template["price_per_hour"])
```

A template is billed at the size it really runs at, at the provider's list price with no markup, in the provider's own
billing increments (per second on most). A template that sets its own vCPU and memory costs that size whatever size
you ask, and a GPU template costs its GPU too. Every template in `templates.list()` carries its `price`, and `quote()`
with the same template returns what the create will cost before you start it. A template whose price is still unknown
runs only on your own provider key: on credits it is skipped with `template_price_unknown`.

## Provider options

Pass a provider's own create fields; only the picked provider's entry is sent, so one call can carry options for every fallback. `provider_sandbox_id` is the id to hand to the vendor's SDK.

```python
sbx = sp.sandboxes.create(
    provider={"order": ["e2b", "modal"]},
    provider_options={
        "e2b": {"template": "my-python-template", "metadata": {"team": "ml"}},
        "modal": {"encryptedPorts": [8080]},
    },
)
print(sbx.provider, sbx.provider_sandbox_id, sbx.provider_metadata)
```

Every provider's fields: https://sandboxplease.com/docs/provider-options

## Snapshots and parallel copies

Set a sandbox up once, snapshot it, then start copies of it to run work in parallel. Needs a provider with the `fork`
(memory and running processes kept) or `snapshot` (filesystem only) feature.

```python
from concurrent.futures import ThreadPoolExecutor

base = sp.sandboxes.create(provider={"require": ["snapshot"]})
base.exec("pip install pytest", check=True)
snap = base.snapshot()
copies = sp.sandboxes.create(from_snapshot=snap["id"], count=5)
with ThreadPoolExecutor() as pool:
    results = list(pool.map(lambda i: copies[i].exec(f"pytest tests/shard_{i}"), range(len(copies))))
for sbx in [base, *copies]:
    sbx.kill()
sp.snapshots.delete(snap["id"])
```

Copies run on the snapshot's provider, size and region, with no fallback. `sp.snapshots.list()` and
`sp.snapshots.get(snapshot_id)` read them back; a snapshot expires after 7 days. With `AsyncSandboxPlease`, run the
copies with `asyncio.gather`.

## Live view

Let a person watch and take over the sandbox's desktop (a sign-in, a CAPTCHA, a visual check): get a link and give it
to them. It opens in their web browser for an hour, with no key in it; anyone with it sees the screen, so send it only
to that person. `view_only=True` lets them watch without control, `kind="browser"` shows only the browser, and
`device_id` shows one of the sandbox's [mobile devices](#mobile-devices). The desktop and the browser need a sandbox
with a desktop: create it with `provider={"require": ["live_view"]}`, or with the desktop template the catalog names
for its provider.

```python
with sp.sandboxes.create(sandbox="e2b", template="desktop") as sbx:
    link = sbx.live_view()
    print(f"Open {link['url']} to watch and control the sandbox (until {link['expires_at']})")
```

Guide: https://sandboxplease.com/docs/live-view

## Mobile devices

Attach cloud devices to an onshore.sh sandbox (the only provider that takes them). Your agent drives them from inside
the sandbox with onshore.sh's device tool, documented by onshore.sh. Kinds: `android_phone`, `android_tablet`, `ios_simulator` (an iPhone), `ipad`, `apple_watch` and
`iphone_duo` (a foldable iPhone). Coming soon: `android_physical`, `android_tv` and `iphone_physical`; asking for one
raises `FeatureNotLiveError` and records your interest.

```python
with sp.sandboxes.create(devices=[{"kind": "android_phone", "os_version": "15"}]) as sbx:
    print(sbx.provider, sbx.devices)  # minisandbox [{'id': ..., 'kind': 'android_phone', 'os_version': '15'}]
```

`sbx.devices` is still a list of the attached devices, and it also drives one from your own code: take a screenshot
(PNG bytes), then tap, swipe, type or press a key. Coordinates are pixels of the screenshot.

```python
from pathlib import Path

with sp.sandboxes.create(devices=[{"kind": "android_phone"}]) as sbx:
    phone = sbx.devices[0].get("id")  # absent while the sandbox is paused
    if phone:
        Path("screen.png").write_bytes(sbx.devices.screenshot(phone))
        sbx.devices.tap(phone, 540, 1200)
        sbx.devices.swipe(phone, 540, 1800, 540, 400)
        sbx.devices.type(phone, "hello")  # 1 to 1000 characters
        sbx.devices.key(phone, "enter")  # "back" (Android only), "home" or "enter"
```

To hand a device to a person instead, get a live view link for it: they see the phone or tablet in their web browser
and tap, swipe and type on it, unless `view_only=True`. The link works for an hour, like any [live view](#live-view).

```python
with sp.sandboxes.create(devices=[{"kind": "android_phone"}]) as sbx:
    phone = sbx.devices[0].get("id")
    if phone:
        print(f"Open {sbx.live_view(device_id=phone)['url']} to use the phone")
```

`AsyncSandbox.devices` takes the same calls with `await`. A device answers once it has booted: until then each call
retries for up to `device_boot_timeout` seconds (60 by default), then raises the API's error with code
`device_booting`. Inputs are not retried on other errors, so a tap never lands twice.

Asking for a coming-soon kind raises `FeatureNotLiveError` and records your interest. Pausing
the sandbox releases its devices and stops their billing; resuming boots new devices of the same kinds, so reinstall
the app after a resume. Guide: https://sandboxplease.com/docs/mobile-devices

Limits: at most 3 devices per sandbox (more raises `InvalidRequestError` with code `too_many_devices`) and 10 attached
at once per workspace, across its running sandboxes (a create or resume past it raises `DeviceLimitError`, with
`in_use`). Need more? Contact support at support@sandboxplease.com.

Each device bills per started minute while attached, on credits even when the sandbox runs on your own provider key,
and a create holds its first 10 minutes. `catalog()` lists every kind with its `price_per_minute` (`None` while a
kind is coming soon); `sbx.device_price_per_minute` is what its devices cost per minute together.

```python
phone = next(d for d in sp.catalog()["devices"] if d["kind"] == "android_phone")
print(f"{phone['label']}: ${phone['price_per_minute']}/min")
```

## App builds

An onshore.sh sandbox builds an Android or iOS app from a project folder inside it and installs it on the sandbox's
device. A sandbox with devices runs there; without devices, create it with `sandbox="minisandbox"`. Other providers
raise `InvalidRequestError` with code `feature_not_supported`.

```python
with sp.sandboxes.create(devices=[{"kind": "android_phone"}]) as sbx:
    started = sbx.builds.create("android", "/home/user/app")
    print(started.get("excluded"))  # secret-like files not sent to the builder, e.g. ['.env']
    build = sbx.builds.wait(started["id"], timeout=30 * 60)
    if build["status"] == "succeeded":
        print(f"Installed on {build['installed_on']} in {build['duration_s']}s")
    else:
        print(build.get("errors"), sbx.builds.logs(build["id"]))
```

`android={"task": ..., "module": ...}` and `ios={"scheme", "workspace", "project", "configuration", "expo_app_dir"}`
pick what to build (`assembleDebug` and `Debug` by default; iOS builds run on the simulator). `install="none"` skips
the install, a device id picks the device. A second build on the same platform raises `build_busy` while one runs:
pass `replace=True` to cancel the first. `wait()` reads the build every 3 seconds and raises `wait_timeout` when its
timeout passes, leaving the build running; `sbx.builds.cancel(build_id)` stops it. `AsyncSandboxPlease` has the same
methods, awaited.

The first build of a platform starts a builder, billed per started minute on credits at onshore.sh's list price, a
higher price in a minute where a build ran than when idle, until 10 minutes without a build. `sbx.builds.list()`
returns the builds and the builders with their `price_per_minute` and `cost`. On your own onshore.sh key, onshore.sh
bills the builder to your account and SandboxPlease bills nothing for it. Guide: https://sandboxplease.com/docs/builds

## Errors

Every error subclasses `SandboxPleaseError` and prints what to do next:

```text
sandboxplease.InsufficientCreditsError: [insufficient_credits] Balance $0.00 is too low to start this sandbox
  hint: Add credits at https://sandboxplease.com/settings/credits or use your own provider key (BYOK) at https://sandboxplease.com/settings/byok.
  docs: https://sandboxplease.com/docs/errors#insufficient_credits
  request: req_6aa641ea3ed59a24cb563a01
```

Branch on `err.code` or the class: `InsufficientCreditsError` (`.balance`), `UpgradeRequiredError` (`upgrade_required`: the free try, no card, does not cover the call; `.upgrade_url`, `.free_seconds_left`; still an
`InsufficientCreditsError`), `KeyLimitError` (the key's credit limit or
daily cap, `.rule`), `NoEligibleProviderError` (`.skipped`), `ProviderError` (`.attempts`), `KeyPolicyError` (`.rule`,
the key policy rule that refused the call), `PermissionDeniedError` (a new account's limits, a suspended account),
`InvalidRequestError`, `NotFoundError`, `SandboxEndedError`, `SandboxPausedError`, `AuthenticationError`,
`RateLimitError` (`.rule` when a key policy limit refused it), `DeviceLimitError`, `APIConnectionError`, `CommandError`,
`FeatureNotLiveError` (`.feature`). `err.hint`, `err.docs_url` and `err.request_id` are there too.

## Configuration

```python
SandboxPlease(
    api_key="sp-v1-...",  # default: SANDBOXPLEASE_API_KEY
    base_url="https://api.sandboxplease.com",  # default: SANDBOXPLEASE_BASE_URL, then this
    timeout=60.0,  # seconds per request
    max_retries=2,  # on 429, 5xx and network errors, with exponential backoff
    device_boot_timeout=60.0,  # seconds sbx.devices calls wait for a device still booting
)
```

Reads, kills, file writes and `sandboxes.create` are retried; `create` sends an `Idempotency-Key`, so a retry never
starts a second sandbox. `exec`, `pause`, `resume`, `snapshot` and device inputs are not retried.

## Development

```bash
uv sync
uv run ruff format --check . && uv run ruff check . && uv run pyright && uv run pytest
```

End-to-end tests and the rest: [CONTRIBUTING.md](https://github.com/minitap-ai/sandboxplease-sdks/blob/main/CONTRIBUTING.md).

## License

MIT
