<p align="center">
  <a href="https://sandboxplease.com">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset=".github/assets/banner-dark.webp">
      <img src=".github/assets/banner.webp" alt="SandboxPlease: one API for every agent sandbox" width="100%">
    </picture>
  </a>
</p>

<p align="center">
  <b>One API for every agent sandbox provider.</b><br>
  Python and TypeScript SDKs for SandboxPlease: create a sandbox on E2B, Daytona, Modal, Vercel Sandbox and more, with routing and fallback across providers.
</p>

<p align="center">
  <a href="https://github.com/minitap-ai/sandboxplease-sdks/actions/workflows/ci.yml"><img src="https://github.com/minitap-ai/sandboxplease-sdks/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-0b0d0e" alt="MIT license"></a>
</p>

<p align="center">
  <a href="https://sandboxplease.com/docs">Docs</a> ·
  <a href="https://sandboxplease.com/agents.md">agents.md</a> ·
  <a href="https://sandboxplease.com/docs/api-reference">API reference</a> ·
  <a href="https://sandboxplease.com/sandboxes">Providers</a> ·
  <a href="https://sandboxplease.com/status">Status</a> ·
  <a href="https://sandboxplease.com/support">Support</a>
</p>

---

## What it does

- One SandboxPlease key and one API for [every provider in the catalog](https://sandboxplease.com/sandboxes). Some providers run only on your own provider key, which you [save once](https://sandboxplease.com/settings/byok)
- Pick a provider, or let [routing](https://sandboxplease.com/docs/routing) pick one, with fallback to another provider when a create fails
- Same calls everywhere: create, run commands, move files, pause, kill
- Also as an MCP server (https://api.sandboxplease.com/mcp) and the sp CLI

## Compare providers

- [Compare providers](https://sandboxplease.com/compare)
- [E2B alternatives](https://sandboxplease.com/sandboxes/e2b/alternatives)
- [Daytona alternatives](https://sandboxplease.com/sandboxes/daytona/alternatives)
- [Modal alternatives](https://sandboxplease.com/sandboxes/modal/alternatives)
- [Benchmarks](https://sandboxplease.com/benchmarks)

## Install

The SDKs are published on [npm](https://www.npmjs.com/package/sandboxplease) and
[PyPI](https://pypi.org/project/sandboxplease/). To build from source, see [Contributing](CONTRIBUTING.md).
Running the quickstart requires SandboxPlease API access and a provider enabled through credits or your own provider key.

```bash
npm install sandboxplease     # Node 20+, Bun, ESM and CommonJS, zero dependencies
pip install sandboxplease     # Python 3.10+, sync and async
export SANDBOXPLEASE_API_KEY=sp-v1-...   # https://sandboxplease.com/settings/keys
```

## Quickstart

**TypeScript**

```ts
import { SandboxPlease } from "sandboxplease";

const sp = new SandboxPlease();
await using sbx = await sp.sandboxes.create();
const { stdout } = await sbx.exec("echo hello from $(hostname)", { check: true });
console.log(`${sbx.provider}: ${stdout}`);
```

**Python**

```python
from sandboxplease import SandboxPlease

with SandboxPlease() as sp, sp.sandboxes.create() as sbx:
    out = sbx.exec("echo hello from $(hostname)", check=True)
    print(f"{sbx.provider}: {out.stdout}")
```

The sandbox starts on the best provider for the job and is killed when the block exits. Pin one with
`"e2b/standard"`, order fallbacks with `provider: { order: ["e2b", "daytona"] }`, or ask for capabilities with
`provider: { require: ["pause", "ports"] }`.

## What's inside

| | |
| --- | --- |
| [`typescript/`](typescript) | `sandboxplease` on npm: [README](typescript/README.md) |
| [`python/`](python) | `sandboxplease` on PyPI: [README](python/README.md) |
| [`examples/`](examples) | Tool loops for OpenAI, Anthropic, the Claude Agent SDK, the Vercel AI SDK, LangChain and OpenAI Agents |
| [`mcp/`](mcp) | A stdio bridge to the SandboxPlease MCP server, for MCP clients that only speak stdio |

Both SDKs cover the same API: create with routing and fallbacks, exec with streaming, files, ports, live view, pause and
resume, snapshots and parallel copies, provider options, the catalog, and errors that say what to do next.

## Contributing

Issues and pull requests are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md). Security reports go to
security@sandboxplease.com, see [SECURITY.md](SECURITY.md). Releases: [RELEASING.md](RELEASING.md).

## License

[MIT](LICENSE). See [Contributors](CONTRIBUTORS.md) for credits.
