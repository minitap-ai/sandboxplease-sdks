// LangChain (createAgent, built on LangGraph): a run_command tool backed by one sandbox per agent run.
// Run: SANDBOXPLEASE_API_KEY=... OPENAI_API_KEY=... npx tsx langchain.ts
import type { BaseChatModel } from "@langchain/core/language_models/chat_models";
import { tool } from "@langchain/core/tools";
import { ChatOpenAI } from "@langchain/openai";
import { createAgent } from "langchain";
import { type Sandbox, SandboxPlease } from "sandboxplease";
import { z } from "zod";

export function sandboxTool(sp = new SandboxPlease()) {
  let sandbox: Promise<Sandbox> | undefined;
  const runCommand = tool(
    async ({ command }) => {
      sandbox ??= sp.sandboxes.create({ timeout: 600 });
      const { exitCode, stdout, stderr } = await (await sandbox).exec(command);
      return JSON.stringify({ exitCode, stdout, stderr });
    },
    {
      name: "run_command",
      description:
        "Run a shell command in a Linux sandbox with Python 3 and Node. Returns exit code, stdout and stderr.",
      schema: z.object({ command: z.string().describe("Shell command, e.g. python3 -c 'print(1+1)'") }),
    },
  );
  return { runCommand, close: async () => (await sandbox)?.kill() };
}

export async function solve(model: BaseChatModel, prompt: string) {
  const { runCommand, close } = sandboxTool();
  try {
    const agent = createAgent({ model, tools: [runCommand] });
    return await agent.invoke({ messages: [{ role: "user", content: prompt }] });
  } finally {
    await close();
  }
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const { messages } = await solve(new ChatOpenAI({ model: "gpt-5-mini" }), "Compute 6*7 with Python in the sandbox.");
  console.log(messages.at(-1)?.content);
}
