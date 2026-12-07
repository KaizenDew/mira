import React, { useState } from "react";
import { Mic, MicOff, Monitor, Pause, Plus, Rocket, SkipBack, SkipForward, Sparkles, Trash2, VolumeX, X } from "lucide-react";
import Orb from "./Orb.jsx";
import { PHASE_LABEL } from "../labels.js";

export default function Presence({ mira }) {
  const { phase, analyserRef, micLevelRef, listening, speechSupported, toggleMic, wakeMode, clapMode, conversing, endConversation, liveState, screenOn, toggleScreen, memory, send, media, hush, addRoutine, deleteRoutine, config } = mira;
  const [adding, setAdding] = useState(false);
  const [rName, setRName] = useState("");
  const [rPrompt, setRPrompt] = useState("");
  const [rTriggers, setRTriggers] = useState("");

  const saveRoutine = (e) => {
    e.preventDefault();
    if (!rName.trim() || !rPrompt.trim()) return;
    const triggers = rTriggers.split(",").map((t) => t.trim()).filter(Boolean);
    addRoutine(rName.trim(), rPrompt.trim(), triggers.length ? triggers : undefined);
    setRName("");
    setRPrompt("");
    setRTriggers("");
    setAdding(false);
  };

  return (
    <aside className="panel presence" aria-label={`${config.assistant_name} durumu`}>
      <div className={`orb-wrap phase-${phase} ${liveState === "on" ? "live-on" : ""}`}>
        <div className="orb-halo">
          <Orb phase={phase} analyserRef={analyserRef} micLevelRef={micLevelRef} live={liveState === "on"} />
        </div>
        <p className="phase" aria-live="polite">
          {phase === "idle" && !config.has_api_key ? "Kurulum gerekli" : PHASE_LABEL[phase]}
          {wakeMode && phase === "idle" && <small className="wake-hint"> · "Hey {config.assistant_name}" açık</small>}
          {clapMode && phase === "idle" && <small className="wake-hint"> · alkış açık</small>}
          {conversing && <small className="wake-hint"> · {liveState === "on" ? "Gemini Live" : liveState === "connecting" ? "Gemini bağlanıyor…" : "sohbet sürüyor"}</small>}
        </p>
        <div className="presence-actions">
          {speechSupported && (
            <button type="button" className={`pill mic-pill ${listening ? "pill-on" : ""}`} onClick={toggleMic}>
              {listening ? <MicOff size={15} /> : <Mic size={15} />} {listening ? "Dinlemeyi bitir" : "Konuş"}
            </button>
          )}
          {phase === "speaking" && (
            <button type="button" className="pill" onClick={hush} title="Sustur (Esc)">
              <VolumeX size={15} /> Sustur
            </button>
          )}
          {conversing && phase !== "speaking" && (
            <button type="button" className="pill" onClick={endConversation} title="Sohbeti bitir (Esc)">
              <X size={15} /> Sohbeti bitir
            </button>
          )}
          {liveState === "on" && (
            screenOn ? (
              <button type="button" className="pill pill-alert" onClick={() => toggleScreen(false)} title="Ekranı paylaşmayı bırak">
                <span className="rec-dot" aria-hidden="true" /> Ekranı görüyor · Bırak
              </button>
            ) : (
              <button type="button" className="pill" onClick={() => toggleScreen(true)} title={`${config.assistant_name} ekranını canlı görsün ("ekranıma bak" demekle aynı)`}>
                <Monitor size={15} /> Ekranı göster
              </button>
            )
          )}
        </div>
      </div>

      <div className="media-row" aria-label="Medya kontrolü">
        <button type="button" className="icon-btn" onClick={() => media("previous")} title="Önceki"><SkipBack size={16} /></button>
        <button type="button" className="icon-btn" onClick={() => media("play_pause")} title="Oynat / duraklat"><Pause size={16} /></button>
        <button type="button" className="icon-btn" onClick={() => media("next")} title="Sonraki"><SkipForward size={16} /></button>
      </div>

      <section className="shelf">
        <header>
          <h2><Sparkles size={14} /> Beceriler</h2>
          <button type="button" className="icon-btn sm" onClick={() => setAdding((a) => !a)} aria-label="Beceri ekle" title="Beceri ekle">
            <Plus size={15} />
          </button>
        </header>
        {adding && (
          <form className="mini-form" onSubmit={saveRoutine}>
            <input placeholder="Ad (ör. Film modu)" aria-label="Beceri adı" value={rName} onChange={(e) => setRName(e.target.value)} />
            <input placeholder="Ne dediğimde? (virgülle ayır)" aria-label="Tetikleyici sözler" value={rTriggers} onChange={(e) => setRTriggers(e.target.value)} />
            <textarea rows={2} placeholder={`${config.assistant_name} ne yapsın?`} value={rPrompt} onChange={(e) => setRPrompt(e.target.value)} />
            <button type="submit" className="btn btn-accent sm">Kaydet</button>
          </form>
        )}
        <ul>
          {memory.routines.map((r) => (
            <li key={r.id ?? r.name} className="shelf-item">
              <button type="button" onClick={() => send(r.prompt)} title={r.prompt}>
                {r.name}
                {r.triggers?.length > 0 && <small>{r.triggers.map((t) => `“${t}”`).join(" · ")}</small>}
              </button>
              <button type="button" className="icon-btn sm ghost" onClick={() => deleteRoutine(r.name)} aria-label={`${r.name} becerisini sil`}>
                <Trash2 size={13} />
              </button>
            </li>
          ))}
          {!adding && <li className="empty-hint">Sohbette "film modu dediğimde …" diyerek öğretebilirsin.</li>}
        </ul>
      </section>

      <section className="shelf">
        <header>
          <h2><Rocket size={14} /> Çalışma profilleri</h2>
        </header>
        <ul>
          {memory.profiles.map((p) => (
            <li key={p.id ?? p.name} className="shelf-item">
              <button type="button" onClick={() => send(`'${p.name}' çalışma profilini başlat.`)} title={(p.apps || []).join(", ")}>
                {p.name}
                <small>{(p.apps || []).join(" · ")}</small>
              </button>
            </li>
          ))}
          {!memory.profiles.length && <li className="empty-hint">"Kodlama profili oluştur: VS Code, Chrome" diyebilirsin.</li>}
        </ul>
      </section>
    </aside>
  );
}
