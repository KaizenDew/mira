import React, { useEffect, useRef } from "react";

// Mira'nın "varlığı": sese ve duruma göre nefes alan, kenarı dalgalanan organik bir küre.
// Renk ve hareket CSS değişkenlerinden okunur, böylece tema değişince küre de uyum sağlar.
const PHASE_ENERGY = { idle: 0.15, listening: 0.55, thinking: 0.4, writing: 0.32, working: 0.5, speaking: 0.8 };
// Saniyedeki kare sayısı: boşta yavaş nefes alır, işlemciyi yormaz
const IDLE_FPS = 15;
const ACTIVE_FPS = 30;
const COLOR_REFRESH_MS = 500; // stil okumak pahalı: her karede değil, arada bir

// Gemini Live açıkken kürenin kenarından taşan, yavaşça dönen renkler
const LIVE_COLORS = ["#6096ff", "#966eff", "#e16edc", "#ff8c78", "#ffbe6e", "#6ecdff", "#6096ff"];

export default function Orb({ phase, analyserRef, micLevelRef, live = false, size = 220 }) {
  const canvasRef = useRef(null);
  const phaseRef = useRef(phase);
  const liveRef = useRef(live);
  useEffect(() => { phaseRef.current = phase; }, [phase]);
  useEffect(() => { liveRef.current = live; }, [live]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas.getContext("2d");
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    ctx.scale(dpr, dpr);

    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    let raf = 0;
    let t = 0;
    let level = 0;
    let voice = 0;
    let liveAmt = 0;
    const freq = new Uint8Array(128);

    let colors = new Map();
    let colorsAt = 0;
    let drawnAt = 0;
    const color = (name) => {
      if (!colors.has(name)) colors.set(name, getComputedStyle(canvas).getPropertyValue(name).trim() || "#e0a26b");
      return colors.get(name);
    };

    const draw = (now) => {
      raf = requestAnimationFrame(draw);
      const p = phaseRef.current;
      const interval = 1000 / (p === "idle" ? IDLE_FPS : ACTIVE_FPS);
      if (now - drawnAt < interval - 2) return;
      // Hareket hızı kare sayısından bağımsız kalsın (eskiden 60 karede çiziliyordu)
      const step = drawnAt ? Math.min((now - drawnAt) / (1000 / 60), 6) : 1;
      drawnAt = now;
      if (now - colorsAt > COLOR_REFRESH_MS) {
        colors = new Map();
        colorsAt = now;
      }
      t += (reduce ? 0.004 : 0.016) * step;

      let audio = 0;
      const an = analyserRef?.current;
      if (an && p === "speaking") {
        an.getByteFrequencyData(freq);
        let sum = 0;
        for (let i = 2; i < 48; i++) sum += freq[i];
        audio = sum / (46 * 255);
      } else if (p === "listening" && micLevelRef?.current) {
        // Gemini Live dinlerken: kullanıcının sesi küreyi canlandırır ("seni duyuyorum")
        audio = Math.min(1, micLevelRef.current * 9);
      }
      // Ses seviyesi 1'i aşmasın: yoksa küre şişip taşıyor ve şekli bozuluyor
      const target = Math.min(1, Math.max(PHASE_ENERGY[p] ?? 0.15, audio * 1.4));
      level += (target - level) * (1 - Math.pow(0.9, step));
      voice += (Math.min(1, audio) - voice) * (1 - Math.pow(0.82, step));
      liveAmt += ((liveRef.current ? 1 : 0) - liveAmt) * (1 - Math.pow(0.95, step));

      const c = size / 2;
      // Ses geldikçe küre biraz büyür (nefes), kenar dalgası ise hep ince kalır
      const base = size * 0.29 * (1 + voice * 0.07);
      ctx.clearRect(0, 0, size, size);

      const tint = color(`--orb-${p}`);
      const glow = ctx.createRadialGradient(c, c, base * 0.2, c, c, base * 1.7);
      glow.addColorStop(0, tint + "55");
      glow.addColorStop(1, tint + "00");
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, size, size);

      // Kürenin kenar şekli: her katman aynı fonksiyonla, farklı hız ve yarıçapla çizilir
      const shape = (r0, amp, layer) => {
        const pts = 96;
        ctx.beginPath();
        for (let i = 0; i <= pts; i++) {
          const a = (i / pts) * Math.PI * 2;
          const wobble =
            Math.sin(a * 2 + t * (1.1 + layer * 0.4)) * 0.45 +
            Math.sin(a * 3 - t * (0.9 + layer * 0.3)) * 0.35 +
            Math.sin(a * 5 + t * (1.7 + layer * 0.2)) * 0.2 * (0.4 + voice) +
            (p === "thinking" || p === "working" || p === "writing" ? Math.sin(a * 8 + t * 4) * 0.25 : 0);
          const r = r0 + wobble * amp;
          const x = c + Math.cos(a) * r;
          const y = c + Math.sin(a) * r;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.closePath();
      };
      const ampFor = (layer) => base * (0.02 + level * 0.045) * (1 - layer * 0.25);

      // Live: kürenin arkasında, kenarını saran bulanık renkli ışıma (ayrı halka yok)
      if (liveAmt > 0.01 && ctx.createConicGradient) {
        const cg = ctx.createConicGradient(t * 0.6, c, c);
        LIVE_COLORS.forEach((col, i) => cg.addColorStop(i / (LIVE_COLORS.length - 1), col));
        ctx.save();
        ctx.filter = `blur(${Math.round(size * 0.05)}px)`;
        ctx.globalAlpha = liveAmt * (0.55 + voice * 0.35);
        shape(base * (1.06 + voice * 0.05), ampFor(0), 0);
        ctx.fillStyle = cg;
        ctx.fill();
        ctx.restore();
      }

      // Üst üste üç yumuşak katman: her biri farklı hızda dalgalanır
      for (let layer = 0; layer < 3; layer++) {
        const r0 = base * (1 - layer * 0.14);
        shape(r0, ampFor(layer), layer);
        const g = ctx.createRadialGradient(c - base * 0.3, c - base * 0.35, base * 0.1, c, c, r0 * 1.1);
        g.addColorStop(0, color("--orb-core"));
        g.addColorStop(1, tint);
        ctx.globalAlpha = layer === 0 ? 1 : 0.35;
        ctx.fillStyle = g;
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [analyserRef, size]);

  return <canvas ref={canvasRef} className="orb" style={{ width: size, height: size }} aria-hidden="true" />;
}
