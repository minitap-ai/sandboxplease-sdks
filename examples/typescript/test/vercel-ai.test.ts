import { MockLanguageModelV4 } from "ai/test";
import { describe, expect, it } from "vitest";
import { solve } from "../vercel-ai.js";
import { live } from "./helpers.js";

const usage = {
  inputTokens: { total: 1, noCache: 1, cacheRead: 0, cacheWrite: 0 },
  outputTokens: { total: 1, text: 1, reasoning: 0 },
};

describe.runIf(live)("Vercel AI SDK", () => {
  it("runs the model's command in a sandbox and feeds the output back", async () => {
    const model = new MockLanguageModelV4({
      doGenerate: [
        {
          content: [
            {
              type: "tool-call",
              toolCallId: "call_1",
              toolName: "run_command",
              input: JSON.stringify({ command: "python3 -c 'print(6*7)'" }),
            },
          ],
          finishReason: { unified: "tool-calls", raw: undefined },
          usage,
          warnings: [],
        },
        {
          content: [{ type: "text", text: "42" }],
          finishReason: { unified: "stop", raw: undefined },
          usage,
          warnings: [],
        },
      ],
    });
    const result = await solve(model, "Compute 6*7 with Python.");
    expect(result.steps[0]?.toolResults[0]?.output).toEqual({ exitCode: 0, stdout: "42\n", stderr: "" });
    expect(result.text).toBe("42");
  });
});
