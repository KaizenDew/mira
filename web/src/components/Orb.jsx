import React, { useEffect, useRef } from "react";

// Mira'nın "varlığı": sese ve duruma göre nefes alan, kenarı dalgalanan organik bir küre.
// Renk ve hareket CSS değişkenlerinden okunur, böylece tema değişince küre de uyum sağlar.
const PHASE_ENERGY = { idle: 0.15, listening: 0.55, thinking: 0.4, writing: 0.32, working: 0.5, speaking: 0.8 };
// Saniyedeki kare sayısı: boşta yavaş nefes alır, işlemciyi yormaz
const IDLE_FPS = 15;
const ACTIVE_FPS = 30;
const COLOR_REFRESH_MS = 500; // stil okumak pahalı: her karede değil, arada bir

export default function Orb({ phase, analyserRef, micLevelRef, size = 220 }) {
  const canvasRef = useRef(null);
  const phaseRef = useRef(phase);
  useEffect(() => { phaseRef.current = phase; }, [phase]);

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
      const target = Math.max(PHASE_ENERGY[p] ?? 0.15, audio * 1.6);
      level += (target - level) * (1 - Math.pow(0.92, step));

      const c = size / 2;
      const base = size * 0.3;
      ctx.clearRect(0, 0, size, size);

      const tint = color(`--orb-${p}`);
      const glow = ctx.createRadialGradient(c, c, base * 0.2, c, c, base * 1.7);
      glow.addColorStop(0, tint + "55");
      glow.addColorStop(1, tint + "00");
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, size, size);

      // Üst üste üç yumuşak katman: her biri farklı hızda dalgalanır
      for (let layer = 0; layer < 3; layer++) {
        const pts = 96;
        const amp = base * (0.04 + level * 0.16) * (1 - layer * 0.25);
        const r0 = base * (1 - layer * 0.14);
        ctx.beginPath();
        for (let i = 0; i <= pts; i++) {
          const a = (i / pts) * Math.PI * 2;
          const wobble =
            Math.sin(a * 3 + t * (1.3 + layer * 0.4)) * 0.6 +
            Math.sin(a * 5 - t * (0.9 + layer * 0.3)) * 0.4 +
            (p === "thinking" || p === "working" || p === "writing" ? Math.sin(a * 8 + t * 4) * 0.25 : 0);
          const r = r0 + wobble * amp;
          const x = c + Math.cos(a) * r;
          const y = c + Math.sin(a) * r;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.closePath();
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
