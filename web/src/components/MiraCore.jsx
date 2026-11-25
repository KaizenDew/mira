import React, { useEffect, useRef, useState } from "react";
import { Mic, MicOff, Plus, Sparkles, Monitor, ClipboardList, Music, X, SkipBack, Play, SkipForward, Layers } from "lucide-react";

const QUICK_ACTIONS = [
  { name: "Chrome'da Spotify Aç", icon: Music, prompt: "Chrome'dan Spotify aç ve oynat." },
  { name: "Ekranıma Bak", icon: Monitor, prompt: "Ekranıma bak ve ne gördüğünü kısaca özetle." },
  { name: "Panoyu Özetle", icon: ClipboardList, prompt: "Panomdaki metni oku ve kısaca özetle." },
];

export default function MiraCore({
  reactorState,
  reactorLabel,
  listening,
  speechSupported,
  routines,
  profiles,
  analyserRef,
  onToggleMic,
  onRunPrompt,
  onAddRoutine,
  onLaunchProfile,
  onMediaAction,
}) {
  const [showForm, setShowForm] = useState(false);
  const [rName, setRName] = useState("");
  const [rPrompt, setRPrompt] = useState("");
  const vizCanvasRef = useRef(null);
  const stateRef = useRef(reactorState);

  useEffect(() => {
    stateRef.current = reactorState;
  }, [reactorState]);

  // Gerçek zamanlı dairesel ses dalgası görselleştiricisi (Web Audio AnalyserNode + akıcı idle animasyonu)
  useEffect(() => {
    const canvas = vizCanvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    let raf = 0;
    const size = 220;
    const cx = size / 2;
    const cy = size / 2;
    const bars = 44;
    const freqBuf = new Uint8Array(64);
    let t = 0;

    const render = () => {
      t += 0.04;
      ctx.clearRect(0, 0, size, size);
      const st = stateRef.current;
      const analyser = analyserRef?.current;
      let hasLiveFreq = false;

      if (st === "speaking" && analyser) {
        analyser.getByteFrequencyData(freqBuf);
        hasLiveFreq = freqBuf.some((v) => v > 4);
      }

      const color =
        st === "listening"
          ? "#34d399"
          : st === "thinking"
          ? "#fbbf24"
          : st === "speaking"
          ? "#c084fc"
          : "#22d3ee";

      for (let i = 0; i < bars; i++) {
        const angle = (i / bars) * Math.PI * 2 - Math.PI / 2;
        let amp = 3 + Math.sin(t + i * 0.35) * 2.2;
        if (st === "speaking") {
          amp = hasLiveFreq
            ? 5 + (freqBuf[i % 32] / 255) * 26
            : 8 + Math.abs(Math.sin(t * 2.6 + i * 0.55)) * 18;
        } else if (st === "listening") {
          amp = 6 + Math.abs(Math.sin(t * 2.1 + i * 0.4)) * 13;
        } else if (st === "thinking") {
          amp = 5 + Math.abs(Math.sin(t * 3.2 + i * 0.3)) * 10;
        }

        const r1 = 68;
        const r2 = r1 + amp;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(angle) * r1, cy + Math.sin(angle) * r1);
        ctx.lineTo(cx + Math.cos(angle) * r2, cy + Math.sin(angle) * r2);
        ctx.strokeStyle = color;
        ctx.globalAlpha = st === "idle" ? 0.35 : 0.85;
        ctx.lineWidth = 2.4;
        ctx.lineCap = "round";
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      raf = requestAnimationFrame(render);
    };

    raf = requestAnimationFrame(render);
    return () => cancelAnimationFrame(raf);
  }, [analyserRef]);

  const handleSave = async (e) => {
    e.preventDefault();
    if (!rName.trim() || !rPrompt.trim()) return;
    await onAddRoutine(rName.trim(), rPrompt.trim());
    setRName("");
    setRPrompt("");
    setShowForm(false);
  };

  return (
    <section className="panel core-panel">
      <div className="core-stage">
        <div className="orb-container" data-state={reactorState}>
          <canvas ref={vizCanvasRef} width={220} height={220} className="viz-canvas" aria-hidden="true" />
          <svg className="orb-svg" viewBox="0 0 220 220" aria-hidden="true">
            <defs>
              <linearGradient id="orbGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stopColor="var(--orb-a)" />
                <stop offset="100%" stopColor="var(--orb-b)" />
              </linearGradient>
              <radialGradient id="coreGlow" cx="50%" cy="50%" r="50%">
                <stop offset="0%" stopColor="var(--orb-a)" stopOpacity="0.45" />
                <stop offset="70%" stopColor="var(--orb-b)" stopOpacity="0.12" />
                <stop offset="100%" stopColor="transparent" stopOpacity="0" />
              </radialGradient>
            </defs>
            <circle cx="110" cy="110" r="102" fill="url(#coreGlow)" />
            <circle
              className="orb-ring-outer"
              cx="110"
              cy="110"
              r="98"
              fill="none"
              stroke="url(#orbGrad)"
              strokeWidth="1.4"
              strokeDasharray="10 8 3 8"
              opacity="0.6"
            />
            <circle
              className="orb-ring-mid"
              cx="110"
              cy="110"
              r="58"
              fill="none"
              stroke="url(#orbGrad)"
              strokeWidth="2.2"
              strokeDasharray="55 30 20 30"
              strokeLinecap="round"
            />
          </svg>

          <button
            className="orb-btn"
            onClick={onToggleMic}
            disabled={!speechSupported}
            title={listening ? "Dinlemeyi durdur" : "Konuşmak için tıkla"}
          >
            {reactorState === "speaking" || reactorState === "listening" ? (
              <div className="eq-bars">
                <span />
                <span />
                <span />
                <span />
                <span />
              </div>
            ) : listening ? (
              <MicOff size={24} />
            ) : (
              <Mic size={24} />
            )}
          </button>
        </div>

        <div className={`state-pill state-${reactorState}`}>{reactorLabel}</div>
        <p className="hint">
          {speechSupported
            ? "Konuşmak için çekirdeğe tıkla veya aşağıdan yaz"
            : "Mikrofon için Edge veya Chrome tarayıcı kullan"}
        </p>

        <div className="media-strip" title="Spotify / YouTube Medya Kontrolü">
          <button onClick={() => onMediaAction("previous")} title="Önceki parça">
            <SkipBack size={14} />
          </button>
          <button onClick={() => onMediaAction("play_pause")} title="Oynat / Duraklat">
            <Play size={14} />
          </button>
          <button onClick={() => onMediaAction("next")} title="Sonraki parça">
            <SkipForward size={14} />
          </button>
        </div>
      </div>

      <div className="section-block">
        <div className="section-head">
          <h2>
            <Sparkles size={13} /> Rutinler
          </h2>
          <button
            className="btn-icon-sm"
            onClick={() => setShowForm((v) => !v)}
            title={showForm ? "Kapat" : "Yeni rutin ekle"}
          >
            {showForm ? <X size={13} /> : <Plus size={13} />}
          </button>
        </div>

        {showForm && (
          <form className="routine-form" onSubmit={handleSave}>
            <input
              type="text"
              placeholder="Rutin adı (ör: Oyun Modu)"
              value={rName}
              onChange={(e) => setRName(e.target.value)}
            />
            <input
              type="text"
              placeholder="Komutlar (ör: Sesi %70 yap, Discord aç)"
              value={rPrompt}
              onChange={(e) => setRPrompt(e.target.value)}
            />
            <button type="submit" className="btn-primary btn-sm">
              Kaydet
            </button>
          </form>
        )}

        <div className="action-list">
          {(routines || []).map((r) => (
            <button
              key={`r-${r.name}`}
              className="action-item routine"
              title={r.prompt}
              onClick={() => onRunPrompt(r.prompt)}
            >
              <span className="action-dot" />
              <span>{r.name}</span>
            </button>
          ))}
        </div>

        <div className="section-head" style={{ marginTop: 14 }}>
          <h2>
            <Layers size={13} /> Çalışma Profilleri
          </h2>
        </div>
        <div className="action-list">
          {(profiles || []).map((p) => (
            <button
              key={`p-${p.name}`}
              className="action-item"
              title={`${p.description || p.name} (${(p.apps || []).join(", ")})`}
              onClick={() => onLaunchProfile && onLaunchProfile(p.name)}
            >
              <Layers size={13} className="action-ico" />
              <span>{p.name}</span>
            </button>
          ))}
        </div>

        <div className="section-head" style={{ marginTop: 14 }}>
          <h2>Hızlı Erişim</h2>
        </div>
        <div className="action-list">
          {QUICK_ACTIONS.map((a) => {
            const Icon = a.icon;
            return (
              <button
                key={a.name}
                className="action-item"
                title={a.prompt}
                onClick={() => onRunPrompt(a.prompt)}
              >
                <Icon size={14} className="action-ico" />
                <span>{a.name}</span>
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}
