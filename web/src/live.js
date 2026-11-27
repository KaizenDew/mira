// Gemini Live için tarayıcı tarafı: mikrofon sesini 16 kHz PCM parçalarına böler, gelen 24 kHz
// sesi kesintisiz çalar ve söz kesilince hemen susar. Bağlantıyı sunucu kurar (bkz. mira/live.py).

import { toPcm16 } from "./mic.js";

export const INPUT_RATE = 16000;
export const OUTPUT_RATE = 24000;
export const CHUNK_MS = 100; // Gemini'ye ~100 ms'lik parçalar gider

export function int16ToBase64(int16) {
  const bytes = new Uint8Array(int16.buffer, int16.byteOffset, int16.byteLength);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

export function base64ToFloat32(b64) {
  const bin = atob(b64);
  const n = Math.floor(bin.length / 2);
  const out = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    let v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8); // little-endian
    if (v >= 0x8000) v -= 0x10000;
    out[i] = v / 0x8000;
  }
  return out;
}

/** Mikrofon karelerini biriktirir; her CHUNK_MS'de bir base64 PCM parçasını onChunk'a verir. */
export function createChunker(onChunk, { chunkMs = CHUNK_MS, rate = INPUT_RATE } = {}) {
  const size = Math.round((rate * chunkMs) / 1000);
  let buf = new Int16Array(size);
  let filled = 0;
  return {
    push(samples, fromRate) {
      const pcm = toPcm16(samples, fromRate, rate);
      let i = 0;
      while (i < pcm.length) {
        const n = Math.min(size - filled, pcm.length - i);
        buf.set(pcm.subarray(i, i + n), filled);
        filled += n;
        i += n;
        if (filled === size) {
          onChunk(int16ToBase64(buf));
          buf = new Int16Array(size);
          filled = 0;
        }
      }
    },
    reset() {
      filled = 0;
    },
  };
}

/**
 * Gelen ses parçalarını art arda, boşluksuz çalar. stop(): söz kesildi, kuyruk hemen boşalır.
 * onPlaying(true/false): konuşma başladı/bitti (küre ve HUD için). analyser: ses dalgası.
 */
export function createPcmPlayer({ onPlaying } = {}) {
  const Ctx = window.AudioContext || window.webkitAudioContext;
  const ctx = new Ctx();
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 256;
  analyser.smoothingTimeConstant = 0.8;
  analyser.connect(ctx.destination);
  let nextAt = 0;
  let sources = new Set();
  let playing = false;

  const setPlaying = (on) => {
    if (playing === on) return;
    playing = on;
    onPlaying?.(on);
  };

  return {
    analyser,
    get playing() {
      return playing;
    },
    enqueue(b64) {
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
      const samples = base64ToFloat32(b64);
      if (!samples.length) return;
      const buffer = ctx.createBuffer(1, samples.length, OUTPUT_RATE);
      buffer.copyToChannel(samples, 0);
      const src = ctx.createBufferSource();
      src.buffer = buffer;
      src.connect(analyser);
      const now = ctx.currentTime;
      // Ağ gecikmesiyle gelen ilk parça için küçük bir tampon: kekeleme olmasın
      if (nextAt < now) nextAt = now + 0.05;
      src.start(nextAt);
      nextAt += buffer.duration;
      sources.add(src);
      setPlaying(true);
      src.onended = () => {
        sources.delete(src);
        if (!sources.size) setPlaying(false);
      };
    },
    stop() {
      for (const s of sources) {
        try { s.onended = null; s.stop(); } catch { /* zaten bitti */ }
      }
      sources = new Set();
      nextAt = 0;
      setPlaying(false);
    },
    close() {
      this.stop();
      ctx.close().catch(() => {});
    },
  };
}
