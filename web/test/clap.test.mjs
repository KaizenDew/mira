// Alkış algılayıcı, yapay seslerle: node --test (web klasöründe `npm test`)
import assert from "node:assert/strict";
import test from "node:test";
import { createClapDetector, FRAME_MS, measureFrame } from "../src/clap.js";

const RATE = 48000;
const FRAME = (RATE * FRAME_MS) / 1000;

// Tekrarlanabilir gürültü
function noiseSource(seed = 7) {
  let s = seed;
  return () => {
    s = (s * 16807) % 2147483647;
    return (s / 2147483647) * 2 - 1;
  };
}

function room(seconds, hiss = 0.002) {
  const rnd = noiseSource(11);
  return Float32Array.from({ length: Math.round(seconds * RATE) }, () => rnd() * hiss);
}

function add(signal, at, seconds, fn) {
  const start = Math.round(at * RATE);
  for (let i = 0; i < seconds * RATE && start + i < signal.length; i++) signal[start + i] += fn(i / RATE);
  return signal;
}

const rnd = noiseSource(3);
const clap = (s, at, level = 0.7) => add(s, at, 0.12, (t) => rnd() * level * Math.exp(-t / 0.015));
const thump = (s, at) => add(s, at, 0.15, (t) => 0.8 * Math.sin(2 * Math.PI * 70 * t) * Math.exp(-t / 0.03));
const voice = (s, at, seconds) =>
  add(s, at, seconds, (t) => 0.4 * Math.sin(2 * Math.PI * 180 * t) + 0.2 * Math.sin(2 * Math.PI * 900 * t));
const loudNoise = (s, at, seconds) => add(s, at, seconds, () => rnd() * 0.5);

function run(signal, sensitivity = "medium") {
  const detect = createClapDetector(sensitivity);
  const events = { clap: 0, double: 0 };
  let previous = 0;
  for (let i = 0; i + FRAME <= signal.length; i += FRAME) {
    const frame = signal.subarray(i, i + FRAME);
    const event = detect(measureFrame(frame, previous));
    previous = frame[frame.length - 1];
    if (event) events[event]++;
  }
  return events;
}

test("iki alkış uyandırır", () => {
  for (const gap of [0.18, 0.35, 0.6]) {
    const s = clap(clap(room(3), 1), 1 + gap);
    assert.equal(run(s).double, 1, `aralık ${gap}`);
  }
});

test("alkış kare sınırının ortasına gelse de duyulur", () => {
  assert.equal(run(clap(clap(room(3), 1.0047), 1.3092)).double, 1);
});

test("tek alkış ya da çok aralıklı iki alkış uyandırmaz", () => {
  assert.deepEqual(run(clap(room(3), 1)), { clap: 1, double: 0 });
  assert.equal(run(clap(clap(room(4), 1), 2.2)).double, 0);
});

test("art arda vuruşlar (ritim, klavye) uyandırmaz", () => {
  let s = room(5);
  for (let i = 0; i < 12; i++) s = clap(s, 1 + i * 0.22);
  assert.equal(run(s).double, 0);
});

test("konuşma, sürekli gürültü ve tok darbeler uyandırmaz", () => {
  const speech = voice(voice(room(4), 1, 0.4), 1.7, 0.4);
  assert.equal(run(speech).double, 0);
  assert.equal(run(loudNoise(loudNoise(room(4), 1, 0.4), 1.8, 0.4)).double, 0);
  assert.equal(run(thump(thump(room(3), 1), 1.35)).double, 0);
});

test("kısık alkış yalnızca yüksek hassasiyette duyulur", () => {
  const s = clap(clap(room(3), 1, 0.12), 1.35, 0.12);
  assert.equal(run(s, "high").double, 1);
  assert.equal(run(s, "low").double, 0);
});

test("uyandırdıktan sonra kısa süre susar, sonra yeniden duyar", () => {
  const s = clap(clap(clap(clap(room(6), 1), 1.3), 4), 4.3);
  assert.equal(run(s).double, 2);
});
