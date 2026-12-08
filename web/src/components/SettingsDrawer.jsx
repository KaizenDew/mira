import React, { useEffect, useState } from "react";
import { Check, Loader2, Play, X } from "lucide-react";
import { BackupSection, McpSection, PluginsSection, MemoriesSection, ProactiveSection, ProvidersSection } from "./SmartSettings.jsx";
import { UpdateNote } from "./Notices.jsx";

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

function ClapSection({ mira }) {
  const [justHeard, setJustHeard] = useState(false);

  useEffect(() => {
    if (!mira.clapHeard || Date.now() - mira.clapHeard > 1500) return undefined;
    setJustHeard(true);
    const t = setTimeout(() => setJustHeard(false), 1500);
    return () => clearTimeout(t);
  }, [mira.clapHeard]);

  return (
    <>
      <Toggle label="Alkışla uyandır" hint="İki kez alkışlayınca bip sesiyle dinlemeye başlar" checked={mira.clapMode} onChange={mira.toggleClap} />
      {mira.clapMode && (
        <div className="voice-row">
          <select value={mira.clapSensitivity} onChange={(e) => mira.chooseClapSensitivity(e.target.value)} aria-label="Alkış hassasiyeti">
            <option value="low">Hassasiyet: düşük (gürültülü ortam)</option>
            <option value="medium">Hassasiyet: orta</option>
            <option value="high">Hassasiyet: yüksek (uzaktan alkış)</option>
          </select>
          <span className="muted" aria-live="polite">{justHeard ? "Alkış duyuldu" : "Dene: alkışla"}</span>
        </div>
      )}
      {mira.clapError && <p className="muted" role="alert">{mira.clapError}</p>}
    </>
  );
}

const REDIRECT_URI = "http://127.0.0.1:8765/api/spotify/callback";

function SpotifySection() {
  const [st, setSt] = useState(null);
  const [cid, setCid] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () =>
    fetch("/api/spotify/status").then((r) => r.json()).then(setSt).catch(() => setSt({ ok: false }));

  useEffect(() => {
    load();
    const onFocus = () => load();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, []);

  const saveId = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErr("");
    const res = await fetch("/api/spotify/client-id", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_id: cid }),
    }).then((r) => r.json()).catch(() => ({ ok: false, error: "Sunucuya ulaşılamadı." }));
    setBusy(false);
    if (!res.ok) return setErr(res.error || "Kaydedilemedi.");
    setErr(res.warning || "");
    setCid("");
    setSt((prev) => ({ ...(prev || {}), api_configured: true }));
    load();
  };

  const disconnect = async () => {
    await fetch("/api/spotify/disconnect", { method: "POST" }).catch(() => {});
    load();
  };

  const devices = (st?.devices || []).map((d) => d.name).filter(Boolean);

  return (
    <section>
      <h3>Spotify</h3>
      {!st ? (
        <p className="muted"><Loader2 size={14} className="spin" /> Durum kontrol ediliyor…</p>
      ) : st.api_connected ? (
        <>
          <p className="muted">
            Bağlı. Şarkılar Spotify'ın kendi API'siyle, pencere açılmadan çalınıyor.
            {devices.length ? ` Cihazlar: ${devices.join(", ")}.` : ""}
          </p>
          <button type="button" className="btn btn-quiet" onClick={disconnect}>Bağlantıyı kes</button>
        </>
      ) : st.api_configured ? (
        <>
          <p className="muted">Client ID kayıtlı. Bir kez Spotify hesabınla izin vermen yeterli (Premium gerekir).</p>
          <a className="btn btn-accent" href="/api/spotify/login" target="_blank" rel="noreferrer">Spotify'a bağlan</a>
        </>
      ) : (
        <form onSubmit={saveId} className="keys">
          <p className="muted">
            <a href="https://developer.spotify.com/dashboard" target="_blank" rel="noreferrer">developer.spotify.com</a>'da
            bir uygulama oluştur, Redirect URI olarak <code>{REDIRECT_URI}</code> yaz, "Web API"yi seç ve Client ID'yi buraya yapıştır.
          </p>
          <label>
            Client ID
            <input type="text" autoComplete="off" spellCheck={false} placeholder="32 karakterlik kod" value={cid} onChange={(e) => setCid(e.target.value)} />
          </label>
          <button type="submit" className="btn btn-accent" disabled={busy || !cid.trim()}>
            {busy ? <Loader2 size={15} className="spin" /> : null} Kaydet
          </button>
        </form>
      )}
      {err && <p className="muted" role="alert">{err}</p>}
    </section>
  );
}

export default function SettingsDrawer({ open, onClose, mira }) {
  const { config } = mira;
  const [keys, setKeys] = useState({ gemini_api_key: "", elevenlabs_api_key: "", local_tts_url: "" });
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saveWarn, setSaveWarn] = useState("");
  const [testing, setTesting] = useState(false);

  if (!open) return null;

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    const res = await mira.saveVoiceKeys(keys);
    setSaving(false);
    setSaveWarn(res.warning || "");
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

        {/* İlk kurulumda yapılacak iş bu: hep en üstte (kayıttan sonra yer değiştirirse deneme sonucu kaybolur) */}
        <ProvidersSection onChange={mira.refreshConfig} onTested={mira.setAiProblem} />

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
          <Toggle label="Canlı sohbet" hint={`Bir kez çağırınca her cevaptan sonra yeniden dinler. "Görüşürüz" deyince ya da sessiz kalınca biter`} checked={mira.liveChat} onChange={mira.toggleLiveChat} />
          {mira.liveChat && (
            <Toggle label="Araya girebilme" hint={`${config.assistant_name} konuşurken konuşmaya başlarsan susar ve seni dinler. Hoparlörde kendi sesine takılırsa kapat`} checked={mira.bargeIn} onChange={mira.toggleBargeIn} />
          )}
          {mira.liveChat && config.has_gemini_tts && (
            <Toggle
              label="Gemini Live"
              hint={
                config.has_gemini_live
                  ? "Canlı sohbet Gemini ile daha hızlı ve doğal olur (ücretsiz kota). Kota bitince ücretsiz sese kendiliğinden döner"
                  : "Şu an kullanılamıyor (kota dolu ya da bağlantı yok); canlı sohbet ücretsiz sesle sürüyor"
              }
              checked={mira.geminiLive}
              onChange={mira.toggleGeminiLive}
            />
          )}
          {mira.speechSupported && <ClapSection mira={mira} />}
          <Toggle label="Derin düşünme" hint="Daha yavaş ama daha dikkatli cevaplar" checked={mira.thinking} onChange={mira.setThinking} />
        </section>

        <ProactiveSection name={config.assistant_name} />
        <MemoriesSection />
        <BackupSection />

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
            {saveWarn && <p className="muted" role="alert">{saveWarn}</p>}
            <button type="submit" className="btn btn-accent" disabled={saving}>
              {saving ? <Loader2 size={15} className="spin" /> : saved ? <Check size={15} /> : null}
              {saved ? "Kaydedildi" : "Kaydet"}
            </button>
          </form>
        </section>

        <SpotifySection />
        <PluginsSection />
        <McpSection />

        <section>
          <h3>Hakkında</h3>
          <dl className="about">
            <dt>Model</dt><dd>{config.model || "—"}</dd>
            <dt>Görsel model</dt><dd>{config.vision_model || "—"}</dd>
            <dt>Güvenlik</dt><dd>{{ balanced: "Dengeli (riskli işlemler onay ister)", safe_only: "Sadece güvenli işlemler", autonomous: "Otonom (onay sormaz)" }[config.security_mode] || config.security_mode}</dd>
            <dt>Veri klasörü</dt><dd>{config.data_dir || "—"}</dd>
          </dl>
        </section>
        <UpdateNote />
      </aside>
    </div>
  );
}
