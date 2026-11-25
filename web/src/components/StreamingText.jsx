import React, { useEffect, useRef, useState } from "react";
import RichText from "./RichText.jsx";

// Model metni düzensiz parçalarla yollar ("B", "ilgisayarın", 200 ms sessizlik, " çok iyi durumda.").
// Bu bileşen gelen metni tamponlayıp sabit, akıcı bir hızla açar; geride kaldıkça hızlanır,
// böylece toplu gelen cevaplar da bir anda dökülmez ama beklemeye de yol açmaz.
const reduceMotion = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

// Yazılırken yarım kalan Markdown işaretlerini gizle ("**kal" -> "kal", yarım ``` bloğu vb.)
function tidyPartial(text) {
  let t = text;
  const fences = (t.match(/```/g) || []).length;
  if (fences % 2 === 1) t += "\n```";
  else {
    const bold = (t.match(/\*\*/g) || []).length;
    if (bold % 2 === 1) {
      const i = t.lastIndexOf("**");
      t = t.slice(0, i) + t.slice(i + 2);
    }
    const ticks = (t.replace(/```/g, "").match(/`/g) || []).length;
    if (ticks % 2 === 1) {
      const i = t.lastIndexOf("`");
      t = t.slice(0, i) + t.slice(i + 1);
    }
    t = t.replace(/\*+$/, "");
  }
  return t;
}

export default function StreamingText({ text, streaming, onProgress }) {
  const full = text || "";
  // Geçmişten yüklenen mesajlar anında, canlı gelenler akıcı biçimde gösterilir
  const [shown, setShown] = useState(() => (streaming && !reduceMotion ? 0 : full.length));
  const shownRef = useRef(shown);
  const targetRef = useRef(full.length);
  const rafRef = useRef(0);
  const lastRef = useRef(0);

  targetRef.current = full.length;

  useEffect(() => {
    if (reduceMotion) {
      setShown(full.length);
      return undefined;
    }
    if (shownRef.current >= full.length) {
      if (shownRef.current > full.length) {
        shownRef.current = full.length;
        setShown(full.length);
      }
      return undefined;
    }
    if (rafRef.current) return undefined;

    const tick = (now) => {
      const dt = lastRef.current ? Math.min(now - lastRef.current, 64) : 16;
      lastRef.current = now;
      const behind = targetRef.current - shownRef.current;
      if (behind <= 0) {
        rafRef.current = 0;
        lastRef.current = 0;
        return;
      }
      // Taban hız ~55 karakter/sn; geride kalan metin arttıkça orantılı hızlan
      const cps = 55 + behind * 4;
      const step = Math.max(1, Math.round((cps * dt) / 1000));
      const next = Math.min(targetRef.current, shownRef.current + step);
      shownRef.current = next;
      setShown(next);
      onProgress?.();
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
    return undefined;
  }, [full.length, onProgress]);

  useEffect(
    () => () => {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = 0;
      lastRef.current = 0;
    },
    []
  );

  const visible = full.slice(0, shown);
  const typing = streaming || shown < full.length;
  return (
    <div className={`mira-text${typing ? " typing" : ""}`}>
      <RichText text={typing ? tidyPartial(visible) : visible} />
    </div>
  );
}
