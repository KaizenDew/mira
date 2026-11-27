import assert from "node:assert/strict";
import test from "node:test";
import { createDictation, PAUSE_MS, WAIT_MS } from "../src/dictation.js";

// SpeechRecognition olayının taklidi: [metin, kesin mi]
const event = (resultIndex, ...parts) => ({
  resultIndex,
  results: parts.map(([transcript, isFinal]) => Object.assign([{ transcript }], { isFinal })),
});

function setup(t) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const sent = [];
  const dictation = createDictation({ onHeard: () => {}, onDone: (text) => sent.push(text) });
  return { dictation, sent, tick: (ms) => t.mock.timers.tick(ms) };
}

test("konuşmaya başlamadan hemen kapanmaz", (t) => {
  const { dictation, sent, tick } = setup(t);
  dictation.start();
  tick(WAIT_MS - 100);
  assert.equal(dictation.active, true);
  tick(200);
  assert.equal(dictation.active, false);
  assert.deepEqual(sent, [""]);
});

test("duraksayarak söylenen cümle tek mesaj olur", (t) => {
  const { dictation, sent, tick } = setup(t);
  dictation.start();
  dictation.result(event(0, ["Spotify'dan", true]));
  tick(PAUSE_MS - 300);
  dictation.result(event(1, ["Spotify'dan", true], ["Tarkan", false]));
  tick(PAUSE_MS - 300);
  dictation.result(event(1, ["Spotify'dan", true], [" Tarkan aç", true]));
  assert.deepEqual(sent, []);
  tick(PAUSE_MS + 10);
  assert.deepEqual(sent, ["Spotify'dan Tarkan aç"]);
});

test("tanıma oturumu kapanıp yeniden açılsa da söylenenler korunur", (t) => {
  const { dictation, sent, tick } = setup(t);
  dictation.start();
  dictation.result(event(0, ["sesi", false]));
  dictation.ended();
  dictation.result(event(0, ["kıs", true]));
  tick(PAUSE_MS + 10);
  assert.deepEqual(sent, ["sesi kıs"]);
});

test("çağrıyla birlikte söylenen komut, devamı gelmezse gönderilir", (t) => {
  const { dictation, sent, tick } = setup(t);
  dictation.start("film zamanı");
  tick(PAUSE_MS + 10);
  assert.deepEqual(sent, ["film zamanı"]);
});

test("düğmeyle bitirme gönderir, iptal göndermez", (t) => {
  const { dictation, sent, tick } = setup(t);
  dictation.start();
  dictation.result(event(0, ["merhaba", false]));
  dictation.finish();
  dictation.start();
  dictation.result(event(0, ["vazgeçtim", false]));
  dictation.cancel();
  tick(WAIT_MS * 2);
  assert.deepEqual(sent, ["merhaba"]);
});
