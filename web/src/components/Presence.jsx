import React, { useState } from "react";
import { Mic, MicOff, Pause, Plus, Rocket, SkipBack, SkipForward, Sparkles, Trash2, VolumeX } from "lucide-react";
import Orb from "./Orb.jsx";
import { PHASE_LABEL } from "../labels.js";

export default function Presence({ mira }) {
  const { phase, analyserRef, listening, speechSupported, toggleMic, wakeMode, memory, send, media, hush, addRoutine, deleteRoutine, config } = mira;
  const [adding, setAdding] = useState(false);
  const [rName, setRName] = useState("");
  const [rPrompt, setRPrompt] = useState("");

  const saveRoutine = (e) => {
    e.preventDefault();
    if (!rName.trim() || !rPrompt.trim()) return;
    addRoutine(rName.trim(), rPrompt.trim());
    setRName("");
    setRPrompt("");
    setAdding(false);
  };

  return (
    <aside className="panel presence" aria-label={`${config.assistant_name} durumu`}>
      <div className={`orb-wrap phase-${phase}`}>
        <Orb phase={phase} analyserRef={analyserRef} />
        <p className="phase" aria-live="polite">
          {PHASE_LABEL[phase]}
          {wakeMode && phase === "idle" && <small className="wake-hint"> · "Hey {config.assistant_name}" açık</small>}
        </p>
        <div className="presence-actions">
          {speechSupported && (
            <button type="button" className={`pill ${listening ? "pill-on" : ""}`} onClick={toggleMic}>
              {listening ? <MicOff size={15} /> : <Mic size={15} />} {listening ? "Dinlemeyi bitir" : "Konuş"}
            </button>
          )}
          {phase === "speaking" && (
            <button type="button" className="pill" onClick={hush} title="Sustur (Esc)">
              <VolumeX size={15} /> Sustur
            </button>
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
          <h2><Sparkles size={14} /> Rutinler</h2>
          <button type="button" className="icon-btn sm" onClick={() => setAdding((a) => !a)} aria-label="Rutin ekle" title="Rutin ekle">
            <Plus size={15} />
          </button>
        </header>
        {adding && (
          <form className="mini-form" onSubmit={saveRoutine}>
            <input placeholder="Ad (ör. Akşam modu)" value={rName} onChange={(e) => setRName(e.target.value)} />
            <textarea rows={2} placeholder={`${config.assistant_name} ne yapsın?`} value={rPrompt} onChange={(e) => setRPrompt(e.target.value)} />
            <button type="submit" className="btn btn-accent sm">Kaydet</button>
          </form>
        )}
        <ul>
          {memory.routines.map((r) => (
            <li key={r.id ?? r.name} className="shelf-item">
              <button type="button" onClick={() => send(r.prompt)} title={r.prompt}>{r.name}</button>
              <button type="button" className="icon-btn sm ghost" onClick={() => deleteRoutine(r.name)} aria-label={`${r.name} rutinini sil`}>
                <Trash2 size={13} />
              </button>
            </li>
          ))}
          {!memory.routines.length && !adding && <li className="empty-hint">Sık yaptığın şeyleri tek tıka bağla.</li>}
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
