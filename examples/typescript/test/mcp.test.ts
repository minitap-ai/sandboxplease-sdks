import { fileURLToPath } from "node:url";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import type { Transport } from "@modelcontextprotocol/sdk/shared/transport.js";
import { describe, expect, it } from "vitest";
import { live } from "./helpers.js";

const stdio = fileURLToPath(new URL("../../../mcp/stdio.mjs", import.meta.url));
const key = process.env.SANDBOXPLEASE_TEST_API_KEY ?? "";
const transports: Record<string, () => Transport> = {
  "hosted (Streamable HTTP)": () =>
    new StreamableHTTPClientTransport(new URL(`${process.env.SANDBOXPLEASE_BASE_URL}/mcp`), {
      requestInit: { headers: { authorization: `Bearer ${key}` } },
    }),
  "local stdio bridge": () =>
    new StdioClientTransport({
      command: process.execPath,
      args: [stdio],
      env: {
        SANDBOXPLEASE_API_KEY: key,
        SANDBOXPLEASE_BASE_URL: process.env.SANDBOXPLEASE_BASE_URL ?? "",
        PATH: process.env.PATH ?? "",
      },
    }),
};

type Result = { isError?: boolean; structuredContent?: Record<string, any>; content: { text: string }[] };

describe.runIf(live).each(Object.entries(transports))("MCP %s", (_, transport) => {
  it("creates a sandbox, runs Python in it and kills it", async () => {
    const client = new Client({ name: "sandboxplease-examples", version: "1.0.0" });
    await client.connect(transport());
    try {
      const call = async (name: string, args: Record<string, unknown>) =>
        (await client.callTool({ name, arguments: args })) as Result;
      const { id } = (await call("create_sandbox", {})).structuredContent!;
      const ran = await call("exec", { sandbox_id: id, cmd: "python3 -c 'print(6*7)'" });
      expect(ran.structuredContent).toMatchObject({ exit_code: 0, stdout: "42\n" });
      expect((await call("kill_sandbox", { sandbox_id: id })).structuredContent).toMatchObject({ status: "killed" });
      const missing = await call("exec", { sandbox_id: id, cmd: "true" });
      expect(JSON.parse(missing.content[0]!.text).error.code).toBe("sandbox_ended");
    } finally {
      await client.close();
    }
  });
});
