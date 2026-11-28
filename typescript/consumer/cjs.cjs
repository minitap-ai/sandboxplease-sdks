const { SandboxPlease, VERSION } = require("sandboxplease");

if (typeof new SandboxPlease({ apiKey: "test" }).sandboxes.create !== "function") {
  throw new Error("the CommonJS build does not expose the client");
}
console.log("cjs ok", VERSION);
