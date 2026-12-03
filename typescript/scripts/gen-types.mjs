// Writes src/wire.ts, the response types of the SDK, from the API's OpenAPI spec (../openapi.json).
// `node scripts/gen-types.mjs --check` fails when src/wire.ts is stale. A schema the spec references but no list below
// classifies fails the run; `--lenient` (the API sync and the CI of its PR) inlines it instead with a warning, so a new
// API schema never blocks the sync: the sync PR's body names it, and the next feature PR classifies it.
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import openapiTS, { astToString } from "openapi-typescript";
import ts from "typescript";

// Spec schemas the SDK exports, under the SDK's name: every schema a user can meet in a response. Every schema they
// reference must be listed here, inlined or external. A schema the spec does not have yet is skipped, so a type can be
// classified before the API sync brings it.
const EXPORTED = {
  Region: "Region",
  SizeName: "SizeName",
  DeviceKind: "DeviceKind",
  FallbackReason: "FallbackReason",
  QuoteUnlock: "QuoteUnlock",
  NetworkPolicy: "NetworkPolicy",
  Gpu: "Gpu",
  Device: "Device",
  Fallback: "Fallback",
  Attempt: "Attempt",
  Skipped: "Skipped",
  Sandbox: "SandboxInfo",
  KillAllResult: "KillAllResult",
  Snapshot: "Snapshot",
  FileEntry: "FileEntry",
  KeyInfo: "KeyInfo",
  QuoteDeviceBilling: "QuoteDeviceBilling",
  QuoteBuilderBilling: "QuoteBuilderBilling",
  TemplatePrice: "TemplatePrice",
  TemplateBilled: "TemplateBilled",
  QuoteCandidate: "QuoteCandidate",
  QuoteLimit: "QuoteLimit",
  QuoteSkip: "QuoteSkip",
  Quote: "Quote",
  ProviderNetwork: "ProviderNetwork",
  CatalogGpu: "CatalogGpu",
  CatalogAccess: "CatalogAccess",
  CatalogProvider: "CatalogProvider",
  CatalogDevice: "CatalogDevice",
  CatalogBuilder: "CatalogBuilder",
  Catalog: "Catalog",
  BaseImage: "BaseImage",
  Template: "Template",
  ProviderTemplates: "ProviderTemplates",
  TemplateList: "TemplateList",
  LiveViewLink: "LiveViewLink",
};
// Written out where they are used rather than exported.
const INLINED = new Set([
  "Billing",
  "NetworkAllow",
  "SandboxSize",
  "SnapshotSize",
  "TemplateSize",
  "BilledPer",
  "QuotePrice",
  "QuoteEstimate",
  "BaseImageProvider",
  "CatalogSize",
  "CatalogBaseImage",
  "TemplatePriceSize",
  "TemplateGpu",
  "TemplateBilledSize",
  "TemplateBilledGpu",
]);
// Typed more precisely by the SDK itself, from the capability catalog.
const EXTERNAL = { CatalogCapabilities: "./capabilities.js" };

const root = new URL("..", import.meta.url);
const target = new URL("src/wire.ts", root);
const spec = JSON.parse(readFileSync(new URL("../openapi.json", root), "utf8"));

const source = ts.createSourceFile("raw.ts", astToString(await openapiTS(spec)), ts.ScriptTarget.Latest, true);
const components = source.statements.find((s) => ts.isInterfaceDeclaration(s) && s.name.text === "components");
const schemasProperty = components.members.find((m) => m.name?.text === "schemas");
const schemas = new Map(schemasProperty.type.members.map((m) => [m.name.text, m]));

const docs = (text) =>
  text.replace(/\/\*\*[\s\S]*?\*\/\s*/g, (comment) => {
    const lines = comment
      .trim()
      .replace(/^\/\*\*|\*\/$/g, "")
      .split("\n")
      .map((l) => l.replace(/^\s*\* ?/, "").trim())
      .filter((l) => l && !l.startsWith("Format:") && !/^@(enum|constant|default)\b/.test(l))
      .map((l) => l.replace(/^@description /, ""));
    return lines.length ? `/** ${lines.join(" ")} */\n` : "";
  });

const lenient = process.argv.includes("--lenient");
const unclassified = new Map();
const resolved = new Map();
const resolve = (name) => {
  if (resolved.has(name)) return resolved.get(name);
  const member = schemas.get(name);
  if (!member) throw new Error(`${name} is not in the spec`);
  let text = member.type.getText(source);
  text = text.replace(/components\["schemas"\]\["(\w+)"\]/g, (_, ref) => {
    if (!EXPORTED[ref] && !EXTERNAL[ref] && !INLINED.has(ref)) {
      unclassified.set(ref, [...(unclassified.get(ref) ?? []), name]);
      if (!lenient) return ref;
    }
    if (INLINED.has(ref) || unclassified.has(ref)) {
      const inner = resolve(ref);
      return /^[{(]/.test(inner) || !inner.includes("|") ? inner : `(${inner})`;
    }
    if (EXPORTED[ref]) return EXPORTED[ref];
    return ref;
  });
  text = docs(text)
    .replace(/\{\s*\[key: string\]: ([^;{}]+);\s*\}/g, "Record<string, $1>")
    .replace(/\(((?:"[^"]*"|\w+)(?: \| (?:"[^"]*"|\w+))+)\)(?!\[)/g, "$1");
  resolved.set(name, text);
  return text;
};

const declarations = Object.entries(EXPORTED)
  .filter(([name]) => schemas.has(name))
  .map(([name, sdkName]) => {
    const member = schemas.get(name);
    const body = resolve(name);
    const doc = docs(
      member
        .getFullText(source)
        .slice(0, member.getStart(source) - member.getFullStart())
        .trim(),
    ).trim();
    const declaration = ts.isTypeLiteralNode(member.type)
      ? `export interface ${sdkName} ${body}`
      : `export type ${sdkName} = ${body};`;
    return doc ? `${doc}\n${declaration}` : declaration;
  });

if (unclassified.size) {
  const list = [...unclassified].map(([ref, users]) => `${ref} (used by ${[...new Set(users)].join(", ")})`);
  const message = `Unclassified spec schemas: ${list.join("; ")}. In typescript/scripts/gen-types.mjs, add each to EXPORTED when a user can meet it in a response (and to the Python re-exports in python/scripts/gen_types.py), else to INLINED.`;
  if (!lenient) {
    console.error(message);
    process.exit(1);
  }
  console.warn(`::warning::${message} Inlined for now.`);
}

const imports = Object.entries(EXTERNAL).map(([name, from]) => `import type { ${name} } from "${from}";`);
const raw = [
  `// Generated by scripts/gen-types.mjs from openapi.json (${spec.info.title} ${spec.info.version}). Do not edit.`,
  ...imports,
  "",
  declarations.join("\n\n"),
  "",
].join("\n");
const formatted = execFileSync(
  new URL("node_modules/.bin/biome", root).pathname,
  ["format", `--stdin-file-path=${target.pathname}`],
  {
    input: raw,
    encoding: "utf8",
  },
);

if (process.argv.includes("--check")) {
  if (readFileSync(target, "utf8") !== formatted) {
    console.error("src/wire.ts is stale: run `pnpm run types`.");
    process.exit(1);
  }
} else {
  writeFileSync(target, formatted);
}
