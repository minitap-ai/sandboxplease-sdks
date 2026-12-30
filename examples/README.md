# Examples

Give an agent a sandbox with the framework you already use. Every example is a short file you can copy, and its integration tests use scripted model responses.

| Framework | File |
|-----------|------|
| Vercel AI SDK | [`typescript/vercel-ai.ts`](typescript/vercel-ai.ts) |
| LangChain / LangGraph (JS) | [`typescript/langchain.ts`](typescript/langchain.ts) |
| Claude Agent SDK | [`typescript/claude-agent-sdk.ts`](typescript/claude-agent-sdk.ts) |
| OpenAI tool calling, no framework | [`typescript/openai-tool-loop.ts`](typescript/openai-tool-loop.ts) |
| OpenAI Agents SDK (Python) | [`python/openai_agents.py`](python/openai_agents.py) |
| OpenAI Agents SDK sandbox client | [`openai_agents_sandbox_runner.py`](openai_agents_sandbox_runner.py) |
| Anthropic tool use, no framework (Python) | [`python/anthropic_tool_loop.py`](python/anthropic_tool_loop.py) |

## Run one

Run these commands from the repository root. For TypeScript examples, build the SDK in `typescript/` first.

```bash
export SANDBOXPLEASE_API_KEY=sp-v1-...   # https://sandboxplease.com/settings/keys
export OPENAI_API_KEY=...                 # or ANTHROPIC_API_KEY, depending on the example

(cd examples/typescript && pnpm install --frozen-lockfile && pnpm exec tsx vercel-ai.ts)
(cd examples/python && uv sync --locked && uv run python openai_agents.py)
(cd examples/python && uv run python ../openai_agents_sandbox_runner.py)
```

## MCP

Agents that speak MCP need no code: point them at `https://api.sandboxplease.com/mcp` with an `Authorization: Bearer` header. For a client that only runs stdio servers, [`../mcp/stdio.mjs`](../mcp/stdio.mjs) bridges stdio to the hosted server (Node 20+, no dependencies):

```bash
SANDBOXPLEASE_API_KEY=sp-v1-... node mcp/stdio.mjs
```

## Test them

Set `SANDBOXPLEASE_TEST_API_KEY` in your shell to a scoped test key for a compatible SandboxPlease API. Run these commands from the repository root. Tests can consume credits.

```bash
(cd examples/typescript && pnpm test)
(cd examples/python && uv run pytest)
```
