from typing import Any

from agents import Model, ModelResponse, Usage
from openai.types.responses import ResponseFunctionToolCall, ResponseOutputMessage, ResponseOutputText

from openai_agents import solve


class ScriptedModel(Model):
    """Asks for one command, then answers with what the tool returned."""

    def __init__(self) -> None:
        self.tool_output: str | None = None

    async def get_response(self, system_instructions: Any, input: Any, *args: Any, **kwargs: Any) -> ModelResponse:
        outputs = [i for i in input if isinstance(i, dict) and i.get("type") == "function_call_output"]
        if not outputs:
            call = ResponseFunctionToolCall(
                type="function_call",
                id="fc_1",
                call_id="call_1",
                name="run_command",
                arguments='{"command": "python3 -c \'print(6*7)\'"}',
            )
            return ModelResponse(output=[call], usage=Usage(), response_id=None)
        self.tool_output = str(outputs[0]["output"])
        text = ResponseOutputText(type="output_text", text="42", annotations=[])
        message = ResponseOutputMessage(
            type="message", id="msg_1", role="assistant", status="completed", content=[text]
        )
        return ModelResponse(output=[message], usage=Usage(), response_id=None)

    def stream_response(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError


async def test_agent_runs_its_command_in_a_sandbox():
    model = ScriptedModel()
    assert await solve("Compute 6*7", model) == "42"
    assert model.tool_output is not None and '"stdout": "42\\n"' in model.tool_output
