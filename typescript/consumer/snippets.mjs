// Writes every TypeScript code block of the given READMEs to snippets/<n>.mts, adding the import and client a snippet assumes.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";

mkdirSync("snippets", { recursive: true });
let n = 0;
for (const readme of process.argv.slice(2)) {
  for (const [, code] of readFileSync(readme, "utf8").matchAll(/^\x60{3}ts\n([\s\S]*?)^\x60{3}$/gm)) {
    const prelude = [];
    if (!/^import /m.test(code)) prelude.push('import { SandboxPlease } from "sandboxplease";');
    if (!/\bconst sp = /.test(code)) prelude.push("declare const sp: SandboxPlease;");
    writeFileSync("snippets/" + ++n + ".mts", ["// " + readme, ...prelude, code + "export {};"].join("\n"));
  }
}
console.log(n + " README snippets");
