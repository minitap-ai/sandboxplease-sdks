import { describe, expect, it } from "vitest";
import { ndjson } from "../src/ndjson.js";

const stream = (...chunks: Uint8Array[]) =>
  new ReadableStream<Uint8Array>({
    start(controller) {
      for (const c of chunks) controller.enqueue(c);
      controller.close();
    },
  });

const collect = async (body: ReadableStream<Uint8Array>) => {
  const out: unknown[] = [];
  for await (const e of ndjson(body)) out.push(e);
  return out;
};

describe("ndjson", () => {
  it("reassembles events split across chunks, including a multi-byte character", async () => {
    const bytes = new TextEncoder().encode('{"type":"stdout","data":"héllo"}\n\n{"type":"exit","exit_code":0}');
    const cut = bytes.indexOf(0xc3) + 1;
    const events = await collect(stream(bytes.slice(0, 5), bytes.slice(5, cut), bytes.slice(cut)));
    expect(events).toEqual([
      { type: "stdout", data: "héllo" },
      { type: "exit", exit_code: 0 },
    ]);
  });
});
