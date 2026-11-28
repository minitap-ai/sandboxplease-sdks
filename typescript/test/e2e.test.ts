import { beforeAll, describe, expect, it } from "vitest";
import {
  CommandError,
  InsufficientCreditsError,
  NoEligibleProviderError,
  SandboxEndedError,
  SandboxPlease,
} from "../src/index.js";

// Runs against a local API started with SANDBOXPLEASE_FAKE_PROVIDERS=1; keys come from scripts/e2e-keys.sh.
const baseURL = process.env.SANDBOXPLEASE_BASE_URL;

describe.skipIf(!baseURL || process.env.SANDBOXPLEASE_E2E_FAKE !== "1")("e2e against fake providers", () => {
  let sp: SandboxPlease;
  beforeAll(() => {
    sp = new SandboxPlease({ apiKey: process.env.SANDBOXPLEASE_TEST_API_KEY ?? "", baseURL });
  });

  it("creates a sandbox, streams exec output, moves files and kills it", async () => {
    const sbx = await sp.sandboxes.create({ sandbox: "e2b/standard", timeout: 600 });
    expect(sbx.provider).toBe("e2b");
    expect((await sp.sandboxes.list()).map((s) => s.id)).toContain(sbx.id);

    const chunks: string[] = [];
    const result = await sbx.exec("echo hi", { onStdout: (d) => chunks.push(d) });
    expect(chunks).toEqual(["hi\n"]);
    expect(result).toEqual({ stdout: "hi\n", stderr: "", exitCode: 0 });

    await sbx.files.write("/app/notes.txt", "héllo");
    expect(await sbx.files.read("/app/notes.txt")).toBe("héllo");
    expect(await sbx.files.list("/app")).toEqual([{ name: "notes.txt", path: "/app/notes.txt", type: "file" }]);
    expect((await sbx.exec("cat /missing")).exitCode).toBe(1);
    await expect(sbx.exec("cat /missing", { check: true })).rejects.toBeInstanceOf(CommandError);
    expect(await sbx.ports.url(3000)).toContain("3000-");

    await sbx.pause();
    expect(sbx.status).toBe("paused");
    await sbx.resume();
    expect(sbx.status).toBe("running");

    await sbx.kill();
    expect((await sp.sandboxes.get(sbx.id)).status).toBe("killed");
    await expect(sbx.exec("echo late")).rejects.toBeInstanceOf(SandboxEndedError);
  });

  it("kills the sandbox when an `await using` scope exits", async () => {
    let id = "";
    {
      await using sbx = await sp.sandboxes.create({ sandbox: "e2b" });
      id = sbx.id;
    }
    expect((await sp.sandboxes.get(id)).status).toBe("killed");
  });

  it("falls back past a provider that lacks a required feature, or reports why none fits", async () => {
    {
      await using sbx = await sp.sandboxes.create({ provider: { order: ["modal"], require: ["ports"] } });
      expect(sbx.provider).not.toBe("modal");
    }

    const err = await sp.sandboxes
      .create({ provider: { only: ["modal"], require: ["ports"], allow_fallbacks: false } })
      .catch((e) => e);
    expect(err).toBeInstanceOf(NoEligibleProviderError);
    expect(err.skipped).toEqual([{ provider: "modal", reason: "does not support ports" }]);
  });

  it("routes on capability values and minimums, naming the one a provider misses", async () => {
    {
      await using sbx = await sp.sandboxes.create({ provider: { require: { pause: true, isolation: "microvm" } } });
      const { providers } = await sp.catalog();
      const facts = providers.find((p) => p.id === sbx.provider)?.capabilities;
      expect([facts?.pause.value, facts?.isolation.value]).toEqual([true, "microvm"]);
    }

    const err = await sp.sandboxes
      .create({ provider: { only: ["e2b"], require: { vcpu: 1000 }, allow_fallbacks: false } })
      .catch((e) => e);
    expect(err).toBeInstanceOf(NoEligibleProviderError);
    expect(err.skipped).toEqual([{ provider: "e2b", reason: "does not support vcpu>=1000" }]);
  });

  it("attaches GPUs on a provider offering them and prices them in", async () => {
    const { providers } = await sp.catalog();
    const t4 = providers
      .filter((p) => !p.byok_only)
      .flatMap((p) => p.gpus.filter((g) => g.type === "T4").map((g) => ({ p, g })))[0]!;
    await using sbx = await sp.sandboxes.create({ gpu: { type: "T4", count: 2 }, provider: { only: [t4.p.id] } });
    expect(sbx.gpu).toEqual({ type: "T4", count: 2, vram_gb: t4.g.vram_gb });
    const size = t4.p.sizes.find((s) => s.name === "standard")!.price_per_hour!;
    const perGpu = t4.g.price_per_gpu_hour + (t4.g.bundled?.price_per_hour ?? 0);
    expect(sbx.pricePerHour).toBeCloseTo((t4.g.bundled ? 0 : size) + 2 * perGpu, 6);
  });

  it("snapshots a sandbox and starts copies of it on the same provider", async () => {
    const sbx = await sp.sandboxes.create({ sandbox: "e2b" });
    await sbx.files.write("/app/marker.txt", "before the snapshot");
    const snap = await sbx.snapshot();
    expect(snap).toMatchObject({ sandbox_id: sbx.id, provider: "e2b", status: "ready" });

    const copies = await sp.sandboxes.create({ fromSnapshot: snap.id, count: 2 });
    expect(copies.map((c) => [c.provider, c.fromSnapshot])).toEqual([
      ["e2b", snap.id],
      ["e2b", snap.id],
    ]);
    expect(await Promise.all(copies.map((c) => c.files.read("/app/marker.txt")))).toEqual([
      "before the snapshot",
      "before the snapshot",
    ]);

    await Promise.all([sbx, ...copies].map((s) => s.kill()));
    expect((await sp.snapshots.delete(snap.id)).status).toBe("deleted");
    expect((await sp.snapshots.list()).map((s) => s.id)).not.toContain(snap.id);
  });

  it("raises InsufficientCreditsError when the account has no credits", async () => {
    const broke = new SandboxPlease({ apiKey: process.env.SANDBOXPLEASE_TEST_BROKE_API_KEY ?? "", baseURL });
    const err = await broke.sandboxes.create({ sandbox: "e2b" }).catch((e) => e);
    expect(err).toBeInstanceOf(InsufficientCreditsError);
    expect(err.balance).toBe(0);
  });

  it("lists the catalog", async () => {
    const { providers } = await sp.catalog();
    expect(providers.find((p) => p.id === "e2b")?.sizes.map((s) => s.name)).toEqual(
      expect.arrayContaining(["small", "standard"]),
    );
  });
});
