// Arayüz dilleri: iki sözlük aynı anahtarlara ve yer tutuculara sahip olmalı.
import assert from "node:assert/strict";
import test from "node:test";
import en from "../src/locales/en.js";
import tr from "../src/locales/tr.js";
import { getLang, setLang, t } from "../src/i18n.js";
import { PHASE_LABEL, PHASE_LABEL_EN, TOOL_LABELS, TOOL_LABELS_EN, phaseLabel, toolLabel } from "../src/labels.js";

const placeholders = (s) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

test("İngilizce ve Türkçe sözlükler aynı anahtarlara sahip", () => {
  assert.deepEqual(Object.keys(en).filter((k) => !(k in tr)), []);
  assert.deepEqual(Object.keys(tr).filter((k) => !(k in en)), []);
});

test("çevirilerde yer tutucular korunur", () => {
  for (const key of Object.keys(tr)) assert.deepEqual(placeholders(en[key]), placeholders(tr[key]), key);
});

test("her araç ve evrenin İngilizce adı var", () => {
  assert.deepEqual(Object.keys(TOOL_LABELS).filter((k) => !TOOL_LABELS_EN[k]), []);
  assert.deepEqual(Object.keys(TOOL_LABELS_EN).filter((k) => !TOOL_LABELS[k]), []);
  assert.deepEqual(Object.keys(PHASE_LABEL).sort(), Object.keys(PHASE_LABEL_EN).sort());
});

test("varsayılan dil Türkçe; dil değişince metinler de değişir", () => {
  assert.equal(getLang(), "tr");
  assert.equal(t("composer.maxImages", { n: 4 }), "Bir mesajda en fazla 4 görsel.");
  assert.equal(toolLabel("open_app"), "Uygulama açtı");
  setLang("en");
  try {
    assert.equal(t("composer.maxImages", { n: 4 }), "Up to 4 images per message.");
    assert.equal(toolLabel("open_app"), "Opened an app");
    assert.equal(toolLabel("ek_minecraft_ac"), "Plugin · minecraft ac");
    assert.equal(phaseLabel("idle"), "Ready");
  } finally {
    setLang("tr");
  }
  assert.equal(phaseLabel("idle"), "Hazır");
  setLang("xx"); // bilinmeyen dil yok sayılır
  assert.equal(getLang(), "tr");
});

test("bilinmeyen anahtar kendisi olarak, eksik değişken olduğu gibi kalır", () => {
  assert.equal(t("yok.boyle"), "yok.boyle");
  assert.equal(t("note.reminder"), "Hatırlatma: {text}");
});
