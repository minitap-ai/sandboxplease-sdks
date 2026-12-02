#!/usr/bin/env node
// SandboxPlease MCP over stdio, for clients that cannot speak HTTP: each JSON-RPC line goes to the hosted /mcp server.
// Usage: SANDBOXPLEASE_API_KEY=sp-v1-... node stdio.mjs   (Node 20+, no dependencies)
import { createInterface } from "node:readline";

const key = process.env.SANDBOXPLEASE_API_KEY;
if (!key) {
  console.error("Set SANDBOXPLEASE_API_KEY. Create a key at https://sandboxplease.com/settings/keys.");
  process.exit(1);
}
const url = `${(process.env.SANDBOXPLEASE_BASE_URL ?? "https://api.sandboxplease.com").replace(/\/$/, "")}/mcp`;
const headers = {
  authorization: `Bearer ${key}`,
  "content-type": "application/json",
  accept: "application/json, text/event-stream",
};
let protocolVersion;

const send = (message) => process.stdout.write(`${JSON.stringify(message)}\n`);
const fail = (id, message, data) =>
  id !== undefined && send({ jsonrpc: "2.0", id, error: { code: -32000, message, ...(data ? { data } : {}) } });

// The API error's reason first, then what to do next; the whole error rides along as `data`.
function describe(error) {
  const lines = [`[${error.code}] ${error.message}`];
  if (error.hint) lines.push(`hint: ${error.hint}`);
  if (error.upgrade_url) lines.push(`upgrade: ${error.upgrade_url}`);
  if (error.request_id) lines.push(`request: ${error.request_id}`);
  return lines.join("\n");
}

async function forward(line) {
  let message;
  try {
    message = JSON.parse(line);
  } catch {
    return send({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "Parse error" } });
  }
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: protocolVersion ? { ...headers, "mcp-protocol-version": protocolVersion } : headers,
      body: line,
    });
    if (res.status === 202) return;
    const body = await res.json().catch(() => undefined);
    if (!res.ok) {
      const error = body?.error;
      if (error?.message) return fail(message.id, describe(error), error);
      return fail(message.id, `${url} answered HTTP ${res.status} without an error body. Retry in a minute.`);
    }
    if (message.method === "initialize") protocolVersion = body?.result?.protocolVersion;
    for (const reply of Array.isArray(body) ? body : [body]) send(reply);
  } catch (err) {
    fail(message.id, `Cannot reach ${url}: ${err.message}`);
  }
}

createInterface({ input: process.stdin }).on("line", (line) => {
  if (line.trim()) void forward(line);
});
