// İki alkışla uyandırma. Ses yalnızca tarayıcıda ölçülür, hiçbir yere gönderilmez.
// Alkış: aniden yükselen, tiz içeren ve hemen sönen kısa bir ses. Konuşma, müzik ve tok darbeler elenir.

import { FRAME_MS, measureFrame, startMicMeter } from "./mic.js";

export { FRAME_MS, measureFrame };

// minPeak: en düşük tepe genliği, jump: arka plan gürültüsünün kaç katı olmalı
export const SENSITIVITY = {
  low: { minPeak: 0.35, jump: 10 },
  medium: { minPeak: 0.18, jump: 7 },
  high: { minPeak: 0.08, jump: 5 },
};

const MIN_BRIGHT = 0.12; // ardışık örnek farkının enerjiye oranı (tiz içerik)
const MAX_DECAY_MS = 180; // alkış bu sürede tepesinin dörtte birine iner
const MIN_GAP_MS = 120; // iki alkış arası
const MAX_GAP_MS = 700;
const CONFIRM_MS = 350; // ikinciden sonra sessizlik: üçüncü vuruş gelirse ritim/klavye sayılır
const COOLDOWN_MS = 1500;

/** Her kare için çağrılır. Dönüş: "clap" (tek alkış), "double" (uyandır) ya da null. Zaman kare sayısıyla ölçülür. */
export function createClapDetector(sensitivity = "medium") {
  const limits = SENSITIVITY[sensitivity] || SENSITIVITY.medium;
  let frames = 0;
  let floor = 0.005;
  let history = [0, 0, 0];
  let candidate = null; // sönmesi beklenen ani ses
  let firstAt = null; // ilk alkışın zamanı
  let confirmAt = null; // çift alkışın kesinleşeceği zaman
  let blockedUntil = 0;

  return function push({ peak, rms, bright }) {
    const now = frames++ * FRAME_MS;
    let event = null;

    if (candidate) {
      candidate.max = Math.max(candidate.max, rms);
      if (rms < candidate.max * 0.25) {
        const gap = firstAt === null ? null : candidate.at - firstAt;
        if (gap !== null && gap >= MIN_GAP_MS && gap <= MAX_GAP_MS) {
          confirmAt = now + CONFIRM_MS;
          firstAt = null;
        } else {
          firstAt = candidate.at;
        }
        candidate = null;
        event = "clap";
      } else if (now - candidate.at >= MAX_DECAY_MS) {
        // Sönmeyen ses alkış değildir
        candidate = null;
        firstAt = null;
        confirmAt = null;
        blockedUntil = now + 300;
      }
    } else if (now >= blockedUntil) {
      const sudden = rms > Math.min(...history) * 3;
      if (sudden && peak >= limits.minPeak && rms > floor * limits.jump && bright >= MIN_BRIGHT) {
        if (confirmAt !== null) {
          confirmAt = null;
          blockedUntil = now + COOLDOWN_MS;
        } else {
          candidate = { at: now, max: rms };
        }
      }
    }

    if (confirmAt !== null && now >= confirmAt) {
      confirmAt = null;
      blockedUntil = now + COOLDOWN_MS;
      event = "double";
    }

    history = [history[1], history[2], rms];
    // Arka plan düzeyi yavaş uyum sağlar; tek bir vuruş onu fırlatmasın
    if (!candidate) floor = Math.max(0.002, floor * 0.97 + Math.min(rms, floor * 3) * 0.03);
    return event;
  };
}

/**
 * Mikrofonu dinlemeye başlar; durdurma işlevini döndürür.
 * onDouble(beep): iki alkış duyuldu; beep() kısa bir onay sesi çalar.
 * AudioWorklet ses iş parçacığında çalıştığı için sekme arka plandayken de algılar.
 */
export function startClapListener({ sensitivity, onClap, onDouble, onError }) {
  const detect = createClapDetector(sensitivity);
  // Gürültü bastırma ve otomatik kazanç alkışı yutar
  const mic = startMicMeter({
    onFrame: (frame) => {
      const event = detect(frame);
      if (event === "clap") onClap?.();
      else if (event === "double") onDouble(mic.beep);
    },
    onError: (message) => onError?.(message === "Mikrofon açılamadı." ? "Mikrofon açılamadı, alkış algılanamıyor." : message),
  });
  return () => mic.stop();
}
