import json
from typing import Any

from anthropic.types import Message, TextBlock, ToolUseBlock, Usage

from anthropic_tool_loop import solve


class ScriptedMessages:
    def __init__(self) -> None:
        self.tool_result: dict[str, Any] | None = None

    def create(self, *, messages: list[Any], **_: Any) -> Message:
        last = messages[-1]["content"]
        if isinstance(last, str):
            command: dict[str, object] = {"command": "python3 -c 'print(6*7)'"}
            block = ToolUseBlock(type="tool_use", id="toolu_1", name="run_command", input=command)
            return self._message([block], "tool_use")
        self.tool_result = json.loads(last[0]["content"])
        return self._message([TextBlock(type="text", text="42")], "end_turn")

    def _message(self, content: list[Any], stop_reason: Any) -> Message:
        usage = Usage(input_tokens=1, output_tokens=1)
        return Message(
            id="msg_1",
            type="message",
            role="assistant",
            model="claude",
            content=content,
            stop_reason=stop_reason,
            usage=usage,
        )


class ScriptedClient:
    def __init__(self) -> None:
        self.messages = ScriptedMessages()


def test_loop_runs_claudes_command_in_a_sandbox():
    client = ScriptedClient()
    assert solve(client, "Compute 6*7") == "42"  # type: ignore[arg-type]
    assert client.messages.tool_result == {"exit_code": 0, "stdout": "42\n", "stderr": ""}
