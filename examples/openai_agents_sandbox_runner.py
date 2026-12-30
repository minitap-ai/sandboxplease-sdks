"""OpenAI Agents SDK sandbox on SandboxPlease.

The agent, manifest and shell capability stay the same. Only the provider changes: E2B, then Daytona.

Run from examples/python, which has the OpenAI Agents SDK installed:

    SANDBOXPLEASE_API_KEY=... OPENAI_API_KEY=... uv run python ../openai_agents_sandbox_runner.py
"""

from __future__ import annotations

import asyncio
import os

from agents.run import RunConfig, Runner
from agents.sandbox import Manifest, SandboxAgent, SandboxRunConfig
from agents.sandbox.capabilities import Shell
from agents.sandbox.entries import File
from sandboxplease.openai_agents import SandboxPleaseSandboxClient, SandboxPleaseSandboxClientOptions

QUESTION = "Summarize this workspace in 2 sentences. Cite the file names you read."


def build_manifest() -> Manifest:
    return Manifest(
        entries={
            "README.md": File(content=b"# Renewal Notes\n\nA tiny account review packet.\n"),
            "customer.md": File(
                content=(
                    b"# Customer\n\n"
                    b"- Name: Northwind Health.\n"
                    b"- Renewal date: 2026-04-15.\n"
                    b"- Risk: unresolved SSO setup.\n"
                )
            ),
        }
    )


def build_agent() -> SandboxAgent[None]:
    return SandboxAgent(
        name="SandboxPlease Sandbox Assistant",
        model=os.environ.get("SANDBOXPLEASE_EXAMPLE_MODEL", "gpt-5-mini"),
        instructions=(
            "Answer questions about the sandbox workspace. Inspect the files before answering "
            "and keep the response concise. Cite the file names you inspected."
        ),
        default_manifest=build_manifest(),
        capabilities=[Shell()],
    )


def run_config(provider: str) -> RunConfig:
    return RunConfig(
        sandbox=SandboxRunConfig(
            client=SandboxPleaseSandboxClient(),
            # Without a fallback, the answer printed for a provider really comes from it.
            options=SandboxPleaseSandboxClientOptions(provider=provider, allow_fallbacks=False),
        ),
        workflow_name="SandboxPlease sandbox example",
    )


async def run(provider: str) -> str:
    result = await Runner.run(build_agent(), QUESTION, run_config=run_config(provider))
    return str(result.final_output)


async def main() -> None:
    os.environ.setdefault("OPENAI_AGENTS_DISABLE_TRACING", "1")
    if not os.environ.get("SANDBOXPLEASE_API_KEY"):
        raise SystemExit("SANDBOXPLEASE_API_KEY must be set before running this example.")
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY must be set before running this example.")
    # Same agent and manifest. The provider is the only change.
    for provider in ("e2b", "daytona"):
        print(f"{provider}: {await run(provider)}")


if __name__ == "__main__":
    asyncio.run(main())
