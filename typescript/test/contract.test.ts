import { beforeAll, describe, expect, it } from "vitest";
import { AuthenticationError, CommandError, NotFoundError, SandboxEndedError, SandboxPlease } from "../src/index.js";

// Provider-agnostic: runs against any SandboxPlease API (with simulated or real providers).
const baseURL = process.env.SANDBOXPLEASE_BASE_URL;
const apiKey = process.env.SANDBOXPLEASE_TEST_API_KEY;

describe.skipIf(!baseURL || !apiKey)("contract with the SandboxPlease API", () => {
  let sp: SandboxPlease;
  beforeAll(() => {
    sp = new SandboxPlease({ apiKey, baseURL });
  });

  it("creates the cheapest sandbox, runs a command, moves a file and kills it", async () => {
    const sbx = await sp.sandboxes.create({ timeout: 300 });
    try {
      expect(sbx.status).toBe("running");
      expect(sbx.pricePerHour).toBeGreaterThanOrEqual(0);

      expect(await sbx.exec("echo contract")).toEqual({ stdout: "contract\n", stderr: "", exitCode: 0 });
      await expect(sbx.exec("exit 3", { check: true })).rejects.toBeInstanceOf(CommandError);

      await sbx.files.write("/tmp/sp-contract.txt", "héllo");
      expect(await sbx.files.read("/tmp/sp-contract.txt")).toBe("héllo");
    } finally {
      await sbx.kill();
    }
    expect((await sp.sandboxes.get(sbx.id)).status).toBe("killed");
    await expect(sbx.exec("echo late")).rejects.toBeInstanceOf(SandboxEndedError);
  }, 120_000);

  it("quotes the provider a create then picks, at the rate it bills", async () => {
    const [first] = (await sp.quote({ timeout: 300 })).candidates;
    const sbx = await sp.sandboxes.create({ timeout: 300 });
    try {
      expect(sbx.provider).toBe(first?.provider);
      expect(sbx.pricePerHour).toBeCloseTo(first?.price_per_hour.total ?? -1, 6);
    } finally {
      await sbx.kill();
    }
  }, 120_000);

  it("maps API errors to typed errors", async () => {
    const stranger = new SandboxPlease({ apiKey: "sp-v1-not-a-real-key", baseURL, maxRetries: 0 });
    await expect(stranger.sandboxes.list()).rejects.toBeInstanceOf(AuthenticationError);
    await expect(sp.sandboxes.get("sbx_does_not_exist")).rejects.toBeInstanceOf(NotFoundError);
  });
});
