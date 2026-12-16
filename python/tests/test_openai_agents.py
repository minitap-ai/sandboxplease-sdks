"""SandboxPlease client for the OpenAI Agents SDK, against a fake model and a fake API."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, cast

import pytest
from agents import Model, ModelResponse, Usage
from agents.run import RunConfig, Runner
from agents.sandbox import Manifest, SandboxAgent, SandboxRunConfig
from agents.sandbox.capabilities import Shell
from agents.sandbox.entries import File, Mount, S3Mount
from agents.sandbox.errors import ExecTimeoutError
from openai.types.responses import ResponseFunctionToolCall, ResponseOutputMessage, ResponseOutputText
from pydantic import ValidationError

from sandboxplease import ExecResult, NotFoundError, SandboxPleaseError
from sandboxplease._async_client import AsyncSandboxPlease
from sandboxplease.openai_agents import (
    SandboxPleaseSandboxClient,
    SandboxPleaseSandboxClientOptions,
    SandboxPleaseSandboxSessionState,
)


class FakeFiles:
    def __init__(self) -> None:
        self.data: dict[str, bytes] = {}

    async def write(self, path: str, content: str | bytes) -> None:
        self.data[path] = content.encode() if isinstance(content, str) else content

    async def read_bytes(self, path: str) -> bytes:
        try:
            return self.data[path]
        except KeyError as exc:
            raise NotFoundError(404, "not_found", "missing") from exc


class FakePorts:
    def __init__(self) -> None:
        self.ports: list[int] = []

    async def url(self, port: int) -> str:
        self.ports.append(port)
        return f"https://{port}-sbx.example.test/view"


class FakeSandbox:
    def __init__(self, sandbox_id: str = "sbx_1", provider: str = "e2b") -> None:
        self.id = sandbox_id
        self.provider = provider
        self.status = "running"
        self.files = FakeFiles()
        self.ports = FakePorts()
        self.execs: list[dict[str, Any]] = []

    async def exec(
        self,
        cmd: str,
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout: int | None = None,
        **_: Any,
    ) -> ExecResult:
        self.execs.append({"cmd": cmd, "cwd": cwd, "env": env, "timeout": timeout})
        if "deadline" in cmd:
            raise SandboxPleaseError(502, "deadline_exceeded", "command timed out")
        return ExecResult("ok\n", "", 0)

    async def kill(self) -> None:
        self.status = "killed"

    async def resume(self) -> None:
        self.status = "running"


class FakeSandboxes:
    def __init__(self, api: FakeAPI) -> None:
        self._api = api

    async def create(self, sandbox: str = "auto", **kwargs: Any) -> FakeSandbox:
        self._api.creates.append({"sandbox": sandbox, **kwargs})
        created = FakeSandbox(f"sbx_{len(self._api.creates)}", provider=sandbox if sandbox != "auto" else "daytona")
        self._api.boxes[created.id] = created
        return created

    async def get(self, sandbox_id: str) -> FakeSandbox:
        try:
            return self._api.boxes[sandbox_id]
        except KeyError as exc:
            raise NotFoundError(404, "not_found", "missing sandbox") from exc


class FakeAPI:
    def __init__(self) -> None:
        self.creates: list[dict[str, Any]] = []
        self.boxes: dict[str, FakeSandbox] = {}
        self.sandboxes = FakeSandboxes(self)


def client(api: FakeAPI | None = None) -> tuple[SandboxPleaseSandboxClient, FakeAPI]:
    fake = api or FakeAPI()
    return SandboxPleaseSandboxClient(cast(AsyncSandboxPlease, fake)), fake


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_rejects_unknown_options_before_a_session_exists():
    with pytest.raises(ValidationError):
        SandboxPleaseSandboxClientOptions(provider="e2b", image="python:3.14")  # pyright: ignore[reportCallIssue]


def test_rejects_blank_provider_and_unknown_require_names():
    with pytest.raises(ValidationError):
        SandboxPleaseSandboxClientOptions(provider="  ")
    with pytest.raises(ValidationError):
        SandboxPleaseSandboxClientOptions(require=["not-a-capability"])
    with pytest.raises(ValidationError):
        SandboxPleaseSandboxClientOptions(require={"nope": True})


@pytest.mark.anyio
async def test_empty_provider_lets_the_router_pick_and_named_provider_is_sent():
    sp, api = client()
    await sp.create(options=SandboxPleaseSandboxClientOptions())
    await sp.create(
        options=SandboxPleaseSandboxClientOptions(
            provider="e2b",
            size="standard",
            timeout=600,
            region="eu",
            order=["e2b", "daytona"],
        )
    )
    assert api.creates[0] == {
        "sandbox": "auto",
        "size": None,
        "provider": None,
        "timeout": None,
        "idle_timeout": None,
        "template": None,
        "network": None,
    }
    assert api.creates[1]["sandbox"] == "e2b"
    assert api.creates[1]["size"] == "standard"
    assert api.creates[1]["timeout"] == 600
    assert api.creates[1]["provider"] == {"region": "eu", "order": ["e2b", "daytona"]}


@pytest.mark.anyio
async def test_unknown_dict_options_do_not_create_a_sandbox():
    sp, api = client()
    with pytest.raises(ValidationError):
        await sp.create(options={"provider": "e2b", "image": "nope"})  # pyright: ignore[reportArgumentType]
    assert api.creates == []


@pytest.mark.anyio
async def test_mounts_are_rejected_before_create():
    sp, api = client()
    manifest = Manifest(
        entries={
            "/data": S3Mount(
                bucket="bucket",
                mount_strategy={"type": "in_container", "pattern": {"type": "rclone"}},  # pyright: ignore[reportArgumentType]
            )
        }
    )
    assert any(isinstance(entry, Mount) for entry in manifest.entries.values())
    with pytest.raises(ValueError, match="does not support mount"):
        await sp.create(manifest=manifest, options=SandboxPleaseSandboxClientOptions())
    assert api.creates == []


@pytest.mark.anyio
async def test_state_round_trip_keeps_the_sandbox_id_and_routing():
    sp, _api = client()
    session = await sp.create(
        options=SandboxPleaseSandboxClientOptions(provider="e2b", timeout=600, region="us", exposed_ports=(3000,))
    )
    payload = sp.serialize_session_state(session.state)
    assert payload["type"] == "sandboxplease"
    assert payload["sandbox_id"] == "sbx_1"  # pyright: ignore[reportUnknownMemberType]
    assert payload["sandbox"] == "e2b"
    assert payload["timeout"] == 600
    restored = sp.deserialize_session_state(dict(payload))
    assert isinstance(restored, SandboxPleaseSandboxSessionState)
    assert restored.sandbox_id == "sbx_1"
    assert restored.timeout == 600
    assert restored.provider_preferences == {"region": "us", "require": ["ports"]}
    assert restored.exposed_ports == (3000,)

    again = sp.serialize_session_state(restored)
    round_trip = sp.deserialize_session_state(dict(again))
    assert isinstance(round_trip, SandboxPleaseSandboxSessionState)
    assert round_trip.sandbox_id == "sbx_1"


@pytest.mark.anyio
async def test_exec_files_timeouts_and_ports():
    sp, api = client()
    session = await sp.create(
        options=SandboxPleaseSandboxClientOptions(provider="daytona", exposed_ports=(8080,), timeout=30)
    )
    result = await session.exec("echo", "hi", shell=False, timeout=2.2)
    assert result.ok()
    assert result.stdout == b"ok\n"
    recorded = api.boxes["sbx_1"].execs[-1]
    assert recorded["cmd"] == "echo hi"
    assert recorded["timeout"] == 3
    assert recorded["cwd"] is None

    with pytest.raises(ExecTimeoutError):
        await session.exec("deadline", shell=False, timeout=1)

    await session.write(Path("notes.txt"), io.BytesIO(b"hello"))
    body = await session.read(Path("notes.txt"))
    assert body.read() == b"hello"
    assert api.boxes["sbx_1"].files.data["/workspace/notes.txt"] == b"hello"

    endpoint = await session.resolve_exposed_port(8080)
    assert endpoint.host == "8080-sbx.example.test"
    assert endpoint.tls is True
    assert endpoint.url_for("http") == "https://8080-sbx.example.test/"
    assert api.boxes["sbx_1"].ports.ports == [8080]
    assert api.creates[0]["provider"] == {"require": ["ports"]}


@pytest.mark.anyio
async def test_resume_reattaches_a_running_sandbox():
    sp, api = client()
    session = await sp.create(options=SandboxPleaseSandboxClientOptions(provider="e2b"))
    payload = sp.serialize_session_state(session.state)
    restored = sp.deserialize_session_state(dict(payload))
    resumed = await sp.resume(restored)
    resumed_state = cast(SandboxPleaseSandboxSessionState, resumed.state)
    assert resumed_state.sandbox_id == "sbx_1"
    assert len(api.creates) == 1
    out = await resumed.exec("printf", "1", shell=False)
    assert out.stdout == b"ok\n"


class ScriptedModel(Model):
    """One shell call, then a short answer. No model API."""

    def __init__(self) -> None:
        self.saw_tool_output = False

    async def get_response(self, system_instructions: Any, input: Any, *args: Any, **kwargs: Any) -> ModelResponse:
        saw_output = False
        items = cast(list[object], input) if isinstance(input, list) else []
        for item in items:
            if isinstance(item, dict) and cast(dict[object, object], item).get("type") == "function_call_output":
                saw_output = True
                break
        if not saw_output:
            call = ResponseFunctionToolCall(
                type="function_call",
                id="fc_1",
                call_id="call_1",
                name="exec_command",
                arguments='{"cmd": "printf hi"}',
            )
            return ModelResponse(output=[call], usage=Usage(), response_id=None)
        self.saw_tool_output = True
        text = ResponseOutputText(type="output_text", text="done", annotations=[])
        message = ResponseOutputMessage(
            type="message", id="msg_1", role="assistant", status="completed", content=[text]
        )
        return ModelResponse(output=[message], usage=Usage(), response_id=None)

    def stream_response(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError


@pytest.mark.anyio
async def test_scripted_agent_runs_the_shell_against_the_fake_api(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENAI_AGENTS_DISABLE_TRACING", "1")
    sp, api = client()
    model = ScriptedModel()
    agent = SandboxAgent(
        name="Sandbox assistant",
        instructions="Use the shell.",
        model=model,
        default_manifest=Manifest(entries={"README.md": File(content=b"Hello\n")}),
        capabilities=[Shell()],
    )
    result = await Runner.run(
        agent,
        "What is in the workspace?",
        run_config=RunConfig(
            sandbox=SandboxRunConfig(
                client=sp,
                options=SandboxPleaseSandboxClientOptions(provider="e2b"),
            )
        ),
    )
    assert result.final_output == "done"
    assert model.saw_tool_output
    commands = [item["cmd"] for item in api.boxes["sbx_1"].execs]
    assert any("printf hi" in cmd for cmd in commands)
    assert api.boxes["sbx_1"].files.data["/workspace/README.md"] == b"Hello\n"
