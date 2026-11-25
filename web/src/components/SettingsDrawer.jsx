import React, { useState } from "react";
import { Check, Loader2, Play, X } from "lucide-react";

function Toggle({ checked, onChange, label, hint }) {
  return (
    <label className="toggle">
      <span>
        <b>{label}</b>
        {hint && <small>{hint}</small>}
      </span>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <i aria-hidden="true" />
    </label>
  );
}

export default function SettingsDrawer({ open, onClose, mira }) {
  const { config } = mira;
  const [keys, setKeys] = useState({ gemini_api_key: "", elevenlabs_api_key: "", local_tts_url: "" });
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [testing, setTesting] = useState(false);

  if (!open) return null;

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    const res = await mira.saveVoiceKeys(keys);
    setSaving(false);
    if (res.ok) {
      setKeys({ gemini_api_key: "", elevenlabs_api_key: "", local_tts_url: "" });
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    }
  };

  const test = async () => {
    setTesting(true);
    await mira.testVoice();
    setTesting(false);
  };

  const providers = [
    config.has_gemini_tts && "Gemini",
    config.has_elevenlabs && "ElevenLabs",
    config.has_local_tts && "Yerel TTS",
  ].filter(Boolean);

  return (
    <div className="scrim" onMouseDown={onClose}>
      <aside className="drawer" role="dialog" aria-label="Ayarlar" onMouseDown={(e) => e.stopPropagation()}>
        <header className="drawer-head">
          <h2>Ayarlar</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Kapat"><X size={18} /></button>
        </header>

        <section>
          <h3>Ses</h3>
          <div className="voice-row">
            <select value={mira.voice} onChange={(e) => mira.chooseVoice(e.target.value)} aria-label="Ses seçimi">
              {(config.voices || []).map((v) => (
                <option key={v.id} value={v.id}>{v.label}</option>
              ))}
            </select>
            <button type="button" className="btn btn-quiet" onClick={test} disabled={testing}>
              {testing ? <Loader2 size={15} className="spin" /> : <Play size={15} />} Dinle
            </button>
          </div>
          <Toggle label="Sesli yanıt" hint="Cevapları cümle cümle okur" checked={mira.speak} onChange={mira.setSpeak} />
          <Toggle label={`"Hey ${config.assistant_name}" modu`} hint="Mikrofon sürekli açık kalır, adını duyunca dinler" checked={mira.wakeMode} onChange={mira.toggleWake} />
          <Toggle label="Derin düşünme" hint="Daha yavaş ama daha dikkatli cevaplar" checked={mira.thinking} onChange={mira.setThinking} />
        </section>

        <section>
          <h3>Doğal ses sağlayıcıları</h3>
          <p className="muted">
            {providers.length ? `Etkin: ${providers.join(", ")}. ` : "Şu an ücretsiz Edge sesleri kullanılıyor. "}
            Anahtarlar yalnızca bu bilgisayardaki <code>.env</code> dosyasına yazılır. Boş bıraktığın alan değişmez.
          </p>
          <form onSubmit={save} className="keys">
            <label>
              Gemini API anahtarı <a href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer">al</a>
              <input type="password" autoComplete="off" placeholder={config.has_gemini_tts ? "Kayıtlı · değiştirmek için yaz" : "AIza…"} value={keys.gemini_api_key} onChange={(e) => setKeys({ ...keys, gemini_api_key: e.target.value })} />
            </label>
            <label>
              ElevenLabs API anahtarı
              <input type="password" autoComplete="off" placeholder={config.has_elevenlabs ? "Kayıtlı · değiştirmek için yaz" : "sk_…"} value={keys.elevenlabs_api_key} onChange={(e) => setKeys({ ...keys, elevenlabs_api_key: e.target.value })} />
            </label>
            <label>
              Yerel TTS adresi
              <input type="text" placeholder={config.has_local_tts ? "Kayıtlı · değiştirmek için yaz" : "http://127.0.0.1:8880/v1/audio/speech"} value={keys.local_tts_url} onChange={(e) => setKeys({ ...keys, local_tts_url: e.target.value })} />
            </label>
            <button type="submit" className="btn btn-accent" disabled={saving}>
              {saving ? <Loader2 size={15} className="spin" /> : saved ? <Check size={15} /> : null}
              {saved ? "Kaydedildi" : "Kaydet"}
            </button>
          </form>
        </section>

        <section>
          <h3>Hakkında</h3>
          <dl className="about">
            <dt>Model</dt><dd>{config.model || "—"}</dd>
            <dt>Görsel model</dt><dd>{config.vision_model || "—"}</dd>
            <dt>Güvenlik</dt><dd>{{ balanced: "Dengeli (riskli işlemler onay ister)", safe_only: "Sadece güvenli işlemler", autonomous: "Otonom (onay sormaz)" }[config.security_mode] || config.security_mode}</dd>
            <dt>Veri klasörü</dt><dd>{config.data_dir || "—"}</dd>
          </dl>
        </section>
      </aside>
    </div>
  );
}
