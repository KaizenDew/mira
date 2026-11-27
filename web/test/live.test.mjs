import assert from "node:assert/strict";
import test from "node:test";
import { base64ToFloat32, createChunker, int16ToBase64 } from "../src/live.js";
import { toPcm16 } from "../src/mic.js";

test("PCM gidiş-dönüş: 16 bit little-endian korunur", () => {
  const pcm = Int16Array.from([0, 1, -1, 32767, -32768, 1234]);
  const back = base64ToFloat32(int16ToBase64(pcm));
  assert.deepEqual(Array.from(back, (v) => Math.round(v * 0x8000)), [0, 1, -1, 32767, -32768, 1234]);
  // Bayt düzeni: 1234 = 0x04D2 -> D2 04
  assert.deepEqual([...Buffer.from(int16ToBase64(Int16Array.from([1234])), "base64")], [0xd2, 0x04]);
});

test("48 kHz mikrofon 16 kHz'e indirilir ve kırpılır", () => {
  const samples = new Float32Array(480).fill(0.5);
  const out = toPcm16(samples, 48000, 16000);
  assert.equal(out.length, 160);
  assert.ok(out.every((v) => Math.abs(v - 0.5 * 0x7fff) < 2));
  const loud = toPcm16(new Float32Array(30).fill(3), 48000, 16000);
  assert.ok(loud.every((v) => v === 0x7fff));
});

test("parçalar tam 100 ms (1600 örnek) olarak gönderilir", () => {
  const chunks = [];
  const chunker = createChunker((b64) => chunks.push(Buffer.from(b64, "base64").length));
  const frame = new Float32Array(480); // 48 kHz'de 10 ms
  for (let i = 0; i < 25; i++) chunker.push(frame, 48000); // 250 ms
  assert.deepEqual(chunks, [3200, 3200]); // 2 parça x 1600 örnek x 2 bayt, kalan 50 ms bekler
});

test("büyük bir kare birden fazla parçaya bölünür", () => {
  const chunks = [];
  const chunker = createChunker((b64) => chunks.push(b64));
  chunker.push(new Float32Array(16000), 16000); // 1 saniye
  assert.equal(chunks.length, 10);
});
