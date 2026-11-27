// İki alkışla uyandırma. Ses yalnızca tarayıcıda ölçülür, hiçbir yere gönderilmez.
// Alkış: aniden yükselen, tiz içeren ve hemen sönen kısa bir ses. Konuşma, müzik ve tok darbeler elenir.

export const FRAME_MS = 10;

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

/** 10 ms'lik örneklerin ölçümü. Kendi kendine yeter: ses iş parçacığına metin olarak da kopyalanır. */
export function measureFrame(samples, previous) {
  let sum = 0;
  let diff = 0;
  let peak = 0;
  let last = previous;
  for (let i = 0; i < samples.length; i++) {
    const x = samples[i];
    const d = x - last;
    last = x;
    sum += x * x;
    diff += d * d;
    if (Math.abs(x) > peak) peak = Math.abs(x);
  }
  return { peak, rms: Math.sqrt(sum / samples.length), bright: sum ? Math.sqrt(diff / sum) : 0 };
}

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

const workletSource = () => `
const measure = (${measureFrame.toString()});
class ClapMeter extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new Float32Array(Math.round(sampleRate * ${FRAME_MS} / 1000));
    this.filled = 0;
    this.previous = 0;
  }
  process(inputs) {
    const input = inputs[0] && inputs[0][0];
    if (input) {
      for (let i = 0; i < input.length; i++) {
        this.frame[this.filled++] = input[i];
        if (this.filled === this.frame.length) {
          this.port.postMessage(measure(this.frame, this.previous));
          this.previous = this.frame[this.filled - 1];
          this.filled = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("mira-clap-meter", ClapMeter);
`;

/**
 * Mikrofonu dinlemeye başlar; durdurma işlevini döndürür.
 * onDouble(beep): iki alkış duyuldu; beep() kısa bir onay sesi çalar.
 * AudioWorklet ses iş parçacığında çalıştığı için sekme arka plandayken de algılar.
 */
export function startClapListener({ sensitivity, onClap, onDouble, onError }) {
  let stopped = false;
  let stream = null;
  let ctx = null;
  const wake = () => { if (ctx?.state === "suspended") ctx.resume().catch(() => {}); };
  const release = () => {
    window.removeEventListener("pointerdown", wake);
    window.removeEventListener("keydown", wake);
    stream?.getTracks().forEach((t) => t.stop());
    if (ctx && ctx.state !== "closed") ctx.close().catch(() => {});
  };

  const beep = () => {
    if (!ctx || ctx.state === "closed") return;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    const t = ctx.currentTime;
    osc.frequency.value = 880;
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.exponentialRampToValueAtTime(0.12, t + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.16);
    osc.connect(gain).connect(ctx.destination);
    osc.start(t);
    osc.stop(t + 0.18);
  };

  (async () => {
    try {
      // Gürültü bastırma ve otomatik kazanç alkışı yutar
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: false, autoGainControl: false },
      });
      if (stopped) return release();
      ctx = new AudioContext();
      const url = URL.createObjectURL(new Blob([workletSource()], { type: "text/javascript" }));
      try {
        await ctx.audioWorklet.addModule(url);
      } finally {
        URL.revokeObjectURL(url);
      }
      if (stopped) return release();
      const meter = new AudioWorkletNode(ctx, "mira-clap-meter");
      const detect = createClapDetector(sensitivity);
      meter.port.onmessage = (e) => {
        if (stopped) return;
        const event = detect(e.data);
        if (event === "clap") onClap?.();
        else if (event === "double") onDouble(beep);
      };
      const mute = ctx.createGain();
      mute.gain.value = 0; // düğüm çalışsın ama mikrofon hoparlöre gitmesin
      ctx.createMediaStreamSource(stream).connect(meter).connect(mute).connect(ctx.destination);
      window.addEventListener("pointerdown", wake);
      window.addEventListener("keydown", wake);
      wake();
    } catch (err) {
      release();
      if (!stopped) {
        onError?.(err?.name === "NotAllowedError" ? "Mikrofon izni verilmedi." : "Mikrofon açılamadı, alkış algılanamıyor.");
      }
    }
  })();

  return () => {
    stopped = true;
    release();
  };
}
