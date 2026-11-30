import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { PHASE_LABEL, TOOL_LABELS, prettyArgs, toolLabel } from "../src/labels.js";

// Python tarafındaki araç adları (mira/tools/schemas/__init__.py içindeki TOOL_RISK sözlüğü)
const schemas = readFileSync(new URL("../../mira/tools/schemas/__init__.py", import.meta.url), "utf8");
const riskBlock = schemas.slice(schemas.indexOf("TOOL_RISK"), schemas.indexOf("}", schemas.indexOf("TOOL_RISK")));
const pythonTools = [...riskBlock.matchAll(/"([a-z0-9_]+)":\s*"(?:safe|confirm)"/g)].map((m) => m[1]);

test("her Python aracının arayüzde Türkçe bir adı var", () => {
  assert.ok(pythonTools.length > 50, "araç listesi okunamadı");
  const missing = pythonTools.filter((name) => !TOOL_LABELS[name]);
  assert.deepEqual(missing, []);
});

test("arayüzde artık var olmayan araç adı kalmadı", () => {
  const stale = Object.keys(TOOL_LABELS).filter((name) => !pythonTools.includes(name));
  assert.deepEqual(stale, []);
});

test("bilinmeyen araç kendi adıyla görünür", () => {
  assert.equal(toolLabel("yeni_arac"), "yeni_arac");
});

test("MCP araçları sunucu adıyla okunur görünür", () => {
  assert.equal(toolLabel("mcp_github_search_repositories"), "MCP · github search repositories");
  assert.equal(toolLabel("ek_minecraft_ac"), "Eklenti · minecraft ac");
});

test("prettyArgs argümanları satır satır yazar, bozuk veride çökmez", () => {
  assert.equal(prettyArgs('{"keys": "win+l", "n": 2, "l": [1]}'), "keys: win+l\nn: 2\nl: [1]");
  assert.equal(prettyArgs({ a: "b" }), "a: b");
  assert.equal(prettyArgs(""), "");
  assert.equal(prettyArgs("{bozuk"), "{bozuk");
});

test("her HUD evresinin etiketi var", () => {
  for (const phase of ["idle", "listening", "thinking", "writing", "working", "speaking"]) assert.ok(PHASE_LABEL[phase], phase);
});
