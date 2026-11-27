import assert from "node:assert/strict";
import test from "node:test";
import { hudTail, hudText } from "../src/hud.js";

test("markdown işaretleri ve kod blokları atılır", () => {
  assert.equal(hudTail("**Tamam**, `kod` ve [bağlantı](https://x.com)\n\n```py\nprint(1)\n```  bitti"), "Tamam, kod ve bağlantı bitti");
  assert.equal(hudTail(""), "");
  assert.equal(hudTail(undefined), "");
});

test("uzun metnin sonu kelime sınırından kırpılır", () => {
  const long = "kelime ".repeat(60).trim();
  const out = hudTail(long, 40);
  assert.ok(out.startsWith("…"));
  assert.ok(out.length <= 41);
  assert.ok(!out.slice(1).startsWith("elime")); // kelimenin ortasından başlamaz
});

test("dinlerken duyulan, konuşurken son cevap gösterilir", () => {
  const messages = [
    { role: "user", text: "selam" },
    { role: "assistant", text: "Merhaba!" },
    { role: "tool", text: "x" },
  ];
  assert.equal(hudText("listening", "sesi kıs", messages), "sesi kıs");
  assert.equal(hudText("speaking", "", messages), "Merhaba!");
  assert.equal(hudText("writing", "", [...messages, { role: "note", tone: "reminder", text: "Su iç" }]), "Su iç");
  assert.equal(hudText("idle", "x", messages), "");
  assert.equal(hudText("speaking", "", []), "");
});
