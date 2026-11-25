import React from "react";
import { VolumeX, Trash2 } from "lucide-react";

export default function TopBar({
  assistantName,
  connected,
  model,
  securityMode,
  voice,
  setVoice,
  speak,
  setSpeak,
  thinking,
  setThinking,
  wakeMode,
  onToggleWake,
  onMute,
  onClear,
}) {
  const shortModel = (model || "nemotron-3-ultra").split("/").pop();

  return (
    <header className="topbar">
      <div className="brand">
        <span className={`dot ${connected ? "online" : ""}`} title={connected ? "Bağlı" : "Bağlanıyor..."} />
        <h1>{(assistantName || "MIRA").toUpperCase()}</h1>
        <span className="badge">{shortModel}</span>
        <span className="badge badge-sec">güvenlik: {securityMode || "balanced"}</span>
      </div>

      <div className="top-controls">
        <select
          className="select-voice"
          value={voice}
          onChange={(e) => setVoice(e.target.value)}
          title="Mira'nın Türkçe sesi"
        >
          <option value="tr-TR-EmelNeural">Ses: Emel</option>
          <option value="tr-TR-AhmetNeural">Ses: Ahmet</option>
        </select>

        <label className="toggle" title="Cevapları cümle cümle sesli oku">
          <input type="checkbox" checked={speak} onChange={(e) => setSpeak(e.target.checked)} />
          <span>Sesli Yanıt</span>
        </label>

        <label className="toggle" title="Derin akıl yürütme modu">
          <input type="checkbox" checked={thinking} onChange={(e) => setThinking(e.target.checked)} />
          <span>Düşünme</span>
        </label>

        <label className="toggle" title="'Hey Mira' deyince otomatik dinle (Edge/Chrome)">
          <input type="checkbox" checked={wakeMode} onChange={(e) => onToggleWake(e.target.checked)} />
          <span>Hey {assistantName || "Mira"}</span>
        </label>

        <button className="btn-ghost" onClick={onMute} title="Konuşmayı sustur (Esc)">
          <VolumeX size={14} /> Sustur
        </button>

        <button className="btn-ghost" onClick={onClear} title="Sohbet geçmişini temizle">
          <Trash2 size={14} /> Temizle
        </button>
      </div>
    </header>
  );
}
