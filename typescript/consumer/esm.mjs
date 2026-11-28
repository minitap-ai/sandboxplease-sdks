import { SandboxPlease, SandboxPleaseError, VERSION } from "sandboxplease";

const sp = new SandboxPlease({ apiKey: "test" });
if (typeof sp.sandboxes.create !== "function" || !(new SandboxPleaseError(400, "x", "y") instanceof Error)) {
  throw new Error("the ESM build does not expose the client");
}
console.log("esm ok", VERSION);
