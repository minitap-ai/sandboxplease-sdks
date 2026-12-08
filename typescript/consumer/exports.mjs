// Every value the type declarations export must exist at runtime, and nothing else, for both the ESM and the CommonJS
// entry. A class re-exported with `export { type X }` is dropped from the JavaScript bundle but can come out of the
// bundled .d.ts as a plain value export: it then type-checks and is undefined when the program runs.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import ts from "typescript";

const root = join(process.cwd(), "node_modules", "sandboxplease");
const entry = JSON.parse(readFileSync(join(root, "package.json"), "utf8")).exports["."];

function declaredValues(file) {
  const program = ts.createProgram([file], { noEmit: true, skipLibCheck: true });
  const checker = program.getTypeChecker();
  const module = checker.getSymbolAtLocation(program.getSourceFile(file));
  return checker
    .getExportsOfModule(module)
    .filter((symbol) => {
      const typeOnly = symbol.declarations?.some(
        (d) => ts.isExportSpecifier(d) && (d.isTypeOnly || d.parent.parent.isTypeOnly),
      );
      const target = symbol.flags & ts.SymbolFlags.Alias ? checker.getAliasedSymbol(symbol) : symbol;
      return !typeOnly && target.flags & ts.SymbolFlags.Value;
    })
    .map((symbol) => symbol.name);
}

function compare(format, declared, runtime) {
  const actual = Object.keys(runtime).filter((name) => runtime[name] !== undefined);
  const missing = declared.filter((name) => !actual.includes(name)).sort();
  const undeclared = actual.filter((name) => !declared.includes(name)).sort();
  if (missing.length) {
    console.error(`${format}: declared in the types but undefined at runtime: ${missing.join(", ")}`);
    console.error("  Export them as values from src/index.ts (no `type` modifier on a class), or not at all.");
  }
  if (undeclared.length) {
    console.error(`${format}: exported at runtime but missing from the types: ${undeclared.join(", ")}`);
  }
  if (!declared.length) console.error(`${format}: found no value export in the types`);
  return missing.length + undeclared.length === 0 && declared.length > 0;
}

const esm = compare("ESM", declaredValues(join(root, entry.import.types)), await import("sandboxplease"));
const cjs = compare(
  "CommonJS",
  declaredValues(join(root, entry.require.types)),
  createRequire(import.meta.url)("sandboxplease"),
);
if (!esm || !cjs) process.exit(1);
console.log("runtime exports match the declared exports (ESM and CommonJS)");
