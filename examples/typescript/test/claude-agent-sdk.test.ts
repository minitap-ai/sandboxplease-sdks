import { describe, expect, it } from "vitest";
import { sandboxServer } from "../claude-agent-sdk.js";
import { live } from "./helpers.js";

describe.runIf(live)("Claude Agent SDK", () => {
  it("runs a command in a sandbox through the in-process tool", async () => {
    const { runCommand, close } = sandboxServer();
    try {
      const result = await runCommand.handler({ command: "python3 -c 'print(6*7)'" }, {});
      expect(JSON.parse((result.content[0] as { text: string }).text)).toEqual({
        exitCode: 0,
        stdout: "42\n",
        stderr: "",
      });
    } finally {
      await close();
    }
  });
});
