import { BaseChatModel } from "@langchain/core/language_models/chat_models";
import { AIMessage, ToolMessage } from "@langchain/core/messages";
import type { ChatResult } from "@langchain/core/outputs";
import { describe, expect, it } from "vitest";
import { solve } from "../langchain.js";
import { live } from "./helpers.js";

class ScriptedChatModel extends BaseChatModel {
  constructor(private readonly replies: AIMessage[]) {
    super({});
  }
  _llmType() {
    return "scripted";
  }
  override bindTools() {
    return this;
  }
  async _generate(): Promise<ChatResult> {
    const message = this.replies.shift() ?? new AIMessage("");
    return { generations: [{ message, text: String(message.content) }] };
  }
}

describe.runIf(live)("LangChain", () => {
  it("runs the model's command in a sandbox and feeds the output back", async () => {
    const model = new ScriptedChatModel([
      new AIMessage({
        content: "",
        tool_calls: [{ id: "call_1", name: "run_command", args: { command: "python3 -c 'print(6*7)'" } }],
      }),
      new AIMessage("42"),
    ]);
    const { messages } = await solve(model, "Compute 6*7 with Python.");
    const result = messages.find((m) => ToolMessage.isInstance(m));
    expect(JSON.parse(String(result?.content))).toEqual({ exitCode: 0, stdout: "42\n", stderr: "" });
    expect(messages.at(-1)?.content).toBe("42");
  });
});
