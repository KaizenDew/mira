import React, { useState } from "react";
import { Mic, MicOff, Monitor, Pause, Plus, Rocket, SkipBack, SkipForward, Sparkles, Trash2, VolumeX, X } from "lucide-react";
import Orb from "./Orb.jsx";
import { phaseLabel } from "../labels.js";
import { t, useLang } from "../i18n.js";

export default function Presence({ mira }) {
  const { phase, analyserRef, micLevelRef, listening, speechSupported, toggleMic, wakeMode, clapMode, conversing, endConversation, liveState, screenOn, toggleScreen, memory, send, media, hush, addRoutine, deleteRoutine, config } = mira;
  useLang();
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
    <aside className="panel presence" aria-label={t("presence.aria", { name: config.assistant_name })}>
      <div className={`orb-wrap phase-${phase} ${liveState === "on" ? "live-on" : ""}`}>
        <div className="orb-halo">
          <Orb phase={phase} analyserRef={analyserRef} micLevelRef={micLevelRef} live={liveState === "on"} />
        </div>
        <p className="phase" aria-live="polite">
          {phase === "idle" && !config.has_api_key ? t("presence.setupNeeded") : phaseLabel(phase)}
          {wakeMode && phase === "idle" && <small className="wake-hint">{t("presence.wakeOn", { name: config.assistant_name })}</small>}
          {clapMode && phase === "idle" && <small className="wake-hint">{t("presence.clapOn")}</small>}
          {conversing && <small className="wake-hint"> · {liveState === "on" ? "Gemini Live" : liveState === "connecting" ? t("presence.liveConnecting") : t("presence.conversing")}</small>}
        </p>
        <div className="presence-actions">
          {speechSupported && (
            <button type="button" className={`pill mic-pill ${listening ? "pill-on" : ""}`} onClick={toggleMic}>
              {listening ? <MicOff size={15} /> : <Mic size={15} />} {listening ? t("presence.stopListening") : t("presence.talk")}
            </button>
          )}
          {phase === "speaking" && (
            <button type="button" className="pill" onClick={hush} title={t("presence.hushTitle")}>
              <VolumeX size={15} /> {t("presence.hush")}
            </button>
          )}
          {conversing && phase !== "speaking" && (
            <button type="button" className="pill" onClick={endConversation} title={t("presence.endTitle")}>
              <X size={15} /> {t("presence.end")}
            </button>
          )}
          {liveState === "on" && (
            screenOn ? (
              <button type="button" className="pill pill-alert" onClick={() => toggleScreen(false)} title={t("presence.stopScreenTitle")}>
                <span className="rec-dot" aria-hidden="true" /> {t("presence.stopScreen")}
              </button>
            ) : (
              <button type="button" className="pill" onClick={() => toggleScreen(true)} title={t("presence.showScreenTitle", { name: config.assistant_name })}>
                <Monitor size={15} /> {t("presence.showScreen")}
              </button>
            )
          )}
        </div>
      </div>

      <div className="media-row" aria-label={t("presence.media")}>
        <button type="button" className="icon-btn" onClick={() => media("previous")} title={t("presence.previous")}><SkipBack size={16} /></button>
        <button type="button" className="icon-btn" onClick={() => media("play_pause")} title={t("presence.playPause")}><Pause size={16} /></button>
        <button type="button" className="icon-btn" onClick={() => media("next")} title={t("presence.next")}><SkipForward size={16} /></button>
      </div>

      <section className="shelf">
        <header>
          <h2><Sparkles size={14} /> {t("presence.skills")}</h2>
          <button type="button" className="icon-btn sm" onClick={() => setAdding((a) => !a)} aria-label={t("presence.addSkill")} title={t("presence.addSkill")}>
            <Plus size={15} />
          </button>
        </header>
        {adding && (
          <form className="mini-form" onSubmit={saveRoutine}>
            <input placeholder={t("presence.skillNamePlaceholder")} aria-label={t("presence.skillName")} value={rName} onChange={(e) => setRName(e.target.value)} />
            <input placeholder={t("presence.triggersPlaceholder")} aria-label={t("presence.triggers")} value={rTriggers} onChange={(e) => setRTriggers(e.target.value)} />
            <textarea rows={2} placeholder={t("presence.promptPlaceholder", { name: config.assistant_name })} value={rPrompt} onChange={(e) => setRPrompt(e.target.value)} />
            <button type="submit" className="btn btn-accent sm">{t("common.save")}</button>
          </form>
        )}
        <ul>
          {memory.routines.map((r) => (
            <li key={r.id ?? r.name} className="shelf-item">
              <button type="button" onClick={() => send(r.prompt)} title={r.prompt}>
                {r.name}
                {r.triggers?.length > 0 && <small>{r.triggers.map((t) => `“${t}”`).join(" · ")}</small>}
              </button>
              <button type="button" className="icon-btn sm ghost" onClick={() => deleteRoutine(r.name)} aria-label={t("presence.deleteSkill", { name: r.name })}>
                <Trash2 size={13} />
              </button>
            </li>
          ))}
          {!adding && <li className="empty-hint">{t("presence.skillsEmpty")}</li>}
        </ul>
      </section>

      <section className="shelf">
        <header>
          <h2><Rocket size={14} /> {t("presence.profiles")}</h2>
        </header>
        <ul>
          {memory.profiles.map((p) => (
            <li key={p.id ?? p.name} className="shelf-item">
              <button type="button" onClick={() => send(t("presence.startProfilePrompt", { name: p.name }))} title={(p.apps || []).join(", ")}>
                {p.name}
                <small>{(p.apps || []).join(" · ")}</small>
              </button>
            </li>
          ))}
          {!memory.profiles.length && <li className="empty-hint">{t("presence.profilesEmpty")}</li>}
        </ul>
      </section>
    </aside>
  );
}
