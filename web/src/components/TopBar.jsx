import React from "react";
import { Play, Volume2, VolumeX, Brain, Radio, Trash2, ShieldCheck, Settings2 } from "lucide-react";

export default function TopBar({
  assistantName,
  connected,
  model,
  securityMode,
  voice,
  voices,
  setVoice,
  onTestVoice,
  onOpenVoiceModal,
  hasElevenLabs,
  testingVoice,
  speak,
  setSpeak,
  thinking,
  setThinking,
  wakeMode,
  onToggleWake,
  isSpeaking,
  onMute,
  onClear,
}) {
  const shortModel = (model || "nemotron-3-ultra").split("/").pop();

  return (
    <header className="topbar">
      <div className="brand">
        <div className={`brand-orb ${connected ? "online" : ""}`} />
        <div className="brand-text">
          <h1>{(assistantName || "MIRA").toUpperCase()}</h1>
          <span className="brand-sub">
            <span className={`status-dot ${connected ? "online" : ""}`} />
            {connected ? "Çevrimiçi" : "Bağlanıyor..."} · {shortModel}
          </span>
        </div>
        <span className="pill-meta" title="Güvenlik politikası">
          <ShieldCheck size={13} /> {securityMode || "balanced"}
        </span>
      </div>

      <div className="top-controls">
        <div className="voice-studio">
          <select
            className="select-voice"
            value={voice}
            onChange={(e) => setVoice(e.target.value)}
            title="Mira'nın sesi"
          >
            {(voices || []).map((v) => (
              <option key={v.id} value={v.id}>
                {v.label}
              </option>
            ))}
          </select>
          <button
            className="btn-icon-sm"
            onClick={onTestVoice}
            disabled={testingVoice}
            title="Seçili sesi önizle"
          >
            <Play size={12} />
          </button>
          <button
            className={`btn-icon-sm ${hasElevenLabs ? "active-el" : ""}`}
            onClick={onOpenVoiceModal}
            title="Ultra gerçekçi insan sesi (ElevenLabs) ayarları"
          >
            <Settings2 size={12} />
          </button>
        </div>

        <button
          className={`pill-toggle ${speak ? "active" : ""}`}
          onClick={() => setSpeak((v) => !v)}
          title="Sesli yanıtı aç/kapat"
        >
          <Volume2 size={14} /> Sesli
        </button>

        <button
          className={`pill-toggle ${thinking ? "active amber" : ""}`}
          onClick={() => setThinking((v) => !v)}
          title="Derin akıl yürütme modu"
        >
          <Brain size={14} /> Düşünme
        </button>

        <button
          className={`pill-toggle ${wakeMode ? "active emerald" : ""}`}
          onClick={() => onToggleWake(!wakeMode)}
          title={`'Hey ${assistantName || "Mira"}' sürekli dinleme`}
        >
          <Radio size={14} /> Hey {assistantName || "Mira"}
        </button>

        <button
          className={`btn-ghost ${isSpeaking ? "btn-danger-glow" : ""}`}
          onClick={onMute}
          title="Konuşmayı sustur (Esc)"
        >
          <VolumeX size={14} /> Sustur
        </button>

        <button className="btn-ghost" onClick={onClear} title="Sohbet geçmişini temizle">
          <Trash2 size={14} />
        </button>
      </div>
    </header>
  );
}
