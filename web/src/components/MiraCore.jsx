import React, { useState } from "react";
import { Mic, MicOff, Plus, Sparkles, Monitor, ClipboardList, Music, X, SkipBack, Play, SkipForward } from "lucide-react";

const QUICK_ACTIONS = [
  { name: "Spotify'da Müzik Çal", icon: Music, prompt: "Spotify'da rahatlatıcı lo-fi müzik çal." },
  { name: "Ekranıma Bak", icon: Monitor, prompt: "Ekranıma bak ve ne gördüğünü kısaca özetle." },
  { name: "Panoyu Özetle", icon: ClipboardList, prompt: "Panomdaki metni oku ve kısaca özetle." },
];

export default function MiraCore({
  reactorState,
  reactorLabel,
  listening,
  speechSupported,
  routines,
  onToggleMic,
  onRunPrompt,
  onAddRoutine,
  onMediaAction,
}) {
  const [showForm, setShowForm] = useState(false);
  const [rName, setRName] = useState("");
  const [rPrompt, setRPrompt] = useState("");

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
              r="96"
              fill="none"
              stroke="url(#orbGrad)"
              strokeWidth="1.5"
              strokeDasharray="10 8 3 8"
              opacity="0.65"
            />
            <circle
              className="orb-ring-mid"
              cx="110"
              cy="110"
              r="80"
              fill="none"
              stroke="url(#orbGrad)"
              strokeWidth="2.5"
              strokeDasharray="70 40 25 40"
              strokeLinecap="round"
            />
            <circle
              className="orb-ring-inner"
              cx="110"
              cy="110"
              r="64"
              fill="none"
              stroke="url(#orbGrad)"
              strokeWidth="1"
              opacity="0.35"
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
