import React, { useEffect, useRef } from "react";

const STATE_PALETTE = {
  idle: { r: 34, g: 211, b: 238, speed: 0.35 },
  listening: { r: 52, g: 211, b: 153, speed: 0.7 },
  thinking: { r: 251, g: 191, b: 36, speed: 1.05 },
  speaking: { r: 168, g: 85, b: 247, speed: 0.85 },
};

export default function NeuralBg({ reactorState = "idle" }) {
  const canvasRef = useRef(null);
  const stateRef = useRef(reactorState);

  useEffect(() => {
    stateRef.current = reactorState;
  }, [reactorState]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    let rafId = 0;
    let w = (canvas.width = window.innerWidth);
    let h = (canvas.height = window.innerHeight);

    const mouse = { x: -9999, y: -9999 };
    const onMove = (e) => { mouse.x = e.clientX; mouse.y = e.clientY; };
    const onResize = () => {
      w = canvas.width = window.innerWidth;
      h = canvas.height = window.innerHeight;
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("resize", onResize);

    const count = Math.min(62, Math.floor((w * h) / 26000));
    const nodes = Array.from({ length: count }, () => ({
      x: Math.random() * w,
      y: Math.random() * h,
      vx: (Math.random() - 0.5) * 0.8,
      vy: (Math.random() - 0.5) * 0.8,
      r: 1.3 + Math.random() * 1.8,
    }));

    const draw = () => {
      const pal = STATE_PALETTE[stateRef.current] || STATE_PALETTE.idle;
      ctx.clearRect(0, 0, w, h);

      for (let i = 0; i < nodes.length; i++) {
        const n = nodes[i];
        n.x += n.vx * pal.speed;
        n.y += n.vy * pal.speed;
        if (n.x < 0 || n.x > w) n.vx *= -1;
        if (n.y < 0 || n.y > h) n.vy *= -1;

        // Fare imlecine nazik çekim
        const mdx = mouse.x - n.x;
        const mdy = mouse.y - n.y;
        const md = Math.hypot(mdx, mdy);
        if (md > 10 && md < 160) {
          n.x += (mdx / md) * 0.35;
          n.y += (mdy / md) * 0.35;
        }

        ctx.beginPath();
        ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(${pal.r}, ${pal.g}, ${pal.b}, 0.52)`;
        ctx.fill();

        for (let j = i + 1; j < nodes.length; j++) {
          const m = nodes[j];
          const dist = Math.hypot(n.x - m.x, n.y - m.y);
          if (dist < 135) {
            const alpha = (1 - dist / 135) * 0.16;
            ctx.beginPath();
            ctx.moveTo(n.x, n.y);
            ctx.lineTo(m.x, m.y);
            ctx.strokeStyle = `rgba(${pal.r}, ${pal.g}, ${pal.b}, ${alpha})`;
            ctx.lineWidth = 0.8;
            ctx.stroke();
          }
        }
      }

      rafId = requestAnimationFrame(draw);
    };

    rafId = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("resize", onResize);
    };
  }, []);

  return <canvas ref={canvasRef} className="neural-bg" aria-hidden="true" />;
}
