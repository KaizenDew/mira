// Mikrofonu ses iş parçacığında (AudioWorklet) dinler. Alkış algılama, araya girme (konuşma algılama)
// ve Gemini Live'a ses akıtma aynı ölçüm düğümünü kullanır.
import { t } from "./i18n.js";

export const FRAME_MS = 10;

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

/** Float örnekleri (-1..1) hedef hıza indirip 16 bit PCM'e çevirir (Gemini Live: 16 kHz, little-endian). */
export function toPcm16(samples, fromRate, toRate = 16000) {
  const ratio = fromRate / toRate;
  const length = Math.floor(samples.length / ratio);
  const out = new Int16Array(length);
  for (let i = 0; i < length; i++) {
    // Basit ortalama: indirgeme sırasında yüksek frekanslar katlanmasın
    const start = Math.floor(i * ratio);
    const end = Math.min(samples.length, Math.floor((i + 1) * ratio)) || start + 1;
    let acc = 0;
    for (let j = start; j < end; j++) acc += samples[j];
    const v = Math.max(-1, Math.min(1, acc / Math.max(1, end - start)));
    out[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
  }
  return out;
}

const workletSource = () => `
const measure = (${measureFrame.toString()});
class MiraMic extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.frame = new Float32Array(Math.round(sampleRate * ${FRAME_MS} / 1000));
    this.filled = 0;
    this.previous = 0;
    this.pcm = Boolean(options.processorOptions && options.processorOptions.pcm);
  }
  process(inputs) {
    const input = inputs[0] && inputs[0][0];
    if (input) {
      for (let i = 0; i < input.length; i++) {
        this.frame[this.filled++] = input[i];
        if (this.filled === this.frame.length) {
          const msg = measure(this.frame, this.previous);
          if (this.pcm) msg.samples = this.frame.slice();
          this.port.postMessage(msg);
          this.previous = this.frame[this.filled - 1];
          this.filled = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("mira-mic", MiraMic);
`;

/**
 * Mikrofonu açar; her 10 ms için onFrame({peak, rms, bright, samples?}, sampleRate) çağrılır.
 * pcm: true ise ham örnekler de gelir. Dönüş: { stop(), beep() }.
 * echoCancellation açık: Mira'nın hoparlörden çıkan sesi büyük ölçüde mikrofondan çıkarılır.
 */
export function startMicMeter({ onFrame, onError, pcm = false, noiseSuppression = false, autoGainControl = false, sampleRate = 0 }) {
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

  const beep = (freq = 880) => {
    if (!ctx || ctx.state === "closed") return;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    const t = ctx.currentTime;
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.exponentialRampToValueAtTime(0.12, t + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.16);
    osc.connect(gain).connect(ctx.destination);
    osc.start(t);
    osc.stop(t + 0.18);
  };

  (async () => {
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression, autoGainControl, channelCount: 1 },
      });
      if (stopped) return release();
      // sampleRate verilirse (Gemini Live: 16 kHz) dönüşümü tarayıcı kendi kaliteli süzgeciyle yapar.
      // Elle ortalama alarak indirgemek yüksek sesleri konuşma bandına katlıyor, tanımayı bozuyordu.
      ctx = sampleRate ? new AudioContext({ sampleRate }) : new AudioContext();
      let source;
      try {
        source = ctx.createMediaStreamSource(stream);
      } catch {
        // Bazı tarayıcılar mikrofonu farklı hızdaki bağlama bağlamaz: varsayılan hıza dön
        ctx.close().catch(() => {});
        ctx = new AudioContext();
        source = ctx.createMediaStreamSource(stream);
      }
      const url = URL.createObjectURL(new Blob([workletSource()], { type: "text/javascript" }));
      try {
        await ctx.audioWorklet.addModule(url);
      } finally {
        URL.revokeObjectURL(url);
      }
      if (stopped) return release();
      const meter = new AudioWorkletNode(ctx, "mira-mic", { processorOptions: { pcm } });
      const rate = ctx.sampleRate;
      meter.port.onmessage = (e) => { if (!stopped) onFrame(e.data, rate); };
      const mute = ctx.createGain();
      mute.gain.value = 0; // düğüm çalışsın ama mikrofon hoparlöre gitmesin
      source.connect(meter).connect(mute).connect(ctx.destination);
      window.addEventListener("pointerdown", wake);
      window.addEventListener("keydown", wake);
      wake();
    } catch (err) {
      release();
      if (!stopped) onError?.(err?.name === "NotAllowedError" ? t("mic.denied") : t("mic.failed"));
    }
  })();

  return {
    beep,
    stop() {
      stopped = true;
      release();
    },
  };
}
