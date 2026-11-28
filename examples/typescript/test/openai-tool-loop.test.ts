import type OpenAI from "openai";
import type { ChatCompletionMessageParam } from "openai/resources/chat/completions";
import { describe, expect, it } from "vitest";
import { solve } from "../openai-tool-loop.js";
import { live } from "./helpers.js";

function scriptedOpenAI(replies: object[]) {
  const seen: ChatCompletionMessageParam[][] = [];
  const client = {
    chat: {
      completions: {
        create: async ({ messages }: { messages: ChatCompletionMessageParam[] }) => {
          seen.push([...messages]);
          return { choices: [{ message: replies.shift() }] };
        },
      },
    },
  };
  return { client: client as unknown as OpenAI, seen };
}

describe.runIf(live)("plain OpenAI tool loop", () => {
  it("runs each requested command in the sandbox and returns the final answer", async () => {
    const { client, seen } = scriptedOpenAI([
      {
        role: "assistant",
        content: null,
        tool_calls: [
          {
            id: "call_1",
            type: "function",
            function: { name: "run_command", arguments: JSON.stringify({ command: "python3 -c 'print(6*7)'" }) },
          },
        ],
      },
      { role: "assistant", content: "42" },
    ]);
    expect(await solve(client, "Compute 6*7 with Python.")).toBe("42");
    expect(seen[1]?.at(-1)).toEqual({
      role: "tool",
      tool_call_id: "call_1",
      content: JSON.stringify({ exitCode: 0, stdout: "42\n", stderr: "" }),
    });
  });
});
