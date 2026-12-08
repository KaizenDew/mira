import React, { useEffect, useState } from "react";
import { Check, Loader2, Play, X } from "lucide-react";
import { BackupSection, McpSection, PluginsSection, MemoriesSection, ProactiveSection, ProvidersSection } from "./SmartSettings.jsx";
import { UpdateNote } from "./Notices.jsx";
import { LANGUAGES, setLang, t, useLang } from "../i18n.js";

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

// Bilerek çevrilmez: hangi dilde olursa olsun okunabilsin
function LanguageSection() {
  const lang = useLang();
  return (
    <section>
      <h3>{t("settings.language")}</h3>
      <div className="range-tabs" role="radiogroup" aria-label={t("settings.language")}>
        {LANGUAGES.map((l) => (
          <button key={l.id} type="button" role="radio" aria-checked={lang === l.id} className={lang === l.id ? "on" : ""} lang={l.id} onClick={() => setLang(l.id)}>
            {l.label}
          </button>
        ))}
      </div>
    </section>
  );
}

function ClapSection({ mira }) {
  useLang();
  const [justHeard, setJustHeard] = useState(false);

  useEffect(() => {
    if (!mira.clapHeard || Date.now() - mira.clapHeard > 1500) return undefined;
    setJustHeard(true);
    const t = setTimeout(() => setJustHeard(false), 1500);
    return () => clearTimeout(t);
  }, [mira.clapHeard]);

  return (
    <>
      <Toggle label={t("settings.clap")} hint={t("settings.clapHint")} checked={mira.clapMode} onChange={mira.toggleClap} />
      {mira.clapMode && (
        <div className="voice-row">
          <select value={mira.clapSensitivity} onChange={(e) => mira.chooseClapSensitivity(e.target.value)} aria-label={t("settings.clapSensitivity")}>
            <option value="low">{t("settings.clapLow")}</option>
            <option value="medium">{t("settings.clapMedium")}</option>
            <option value="high">{t("settings.clapHigh")}</option>
          </select>
          <span className="muted" aria-live="polite">{justHeard ? t("settings.clapHeard") : t("settings.clapTry")}</span>
        </div>
      )}
      {mira.clapError && <p className="muted" role="alert">{mira.clapError}</p>}
    </>
  );
}

const REDIRECT_URI = "http://127.0.0.1:8765/api/spotify/callback";

function SpotifySection() {
  useLang();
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
    }).then((r) => r.json()).catch(() => ({ ok: false, error: t("common.serverUnreachable") }));
    setBusy(false);
    if (!res.ok) return setErr(res.error || t("common.saveFailed"));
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
        <p className="muted"><Loader2 size={14} className="spin" /> {t("spotify.checking")}</p>
      ) : st.api_connected ? (
        <>
          <p className="muted">
            {t("spotify.connected")}
            {devices.length ? t("spotify.devices", { list: devices.join(", ") }) : ""}
          </p>
          <button type="button" className="btn btn-quiet" onClick={disconnect}>{t("spotify.disconnect")}</button>
        </>
      ) : st.api_configured ? (
        <>
          <p className="muted">{t("spotify.idSaved")}</p>
          <a className="btn btn-accent" href="/api/spotify/login" target="_blank" rel="noreferrer">{t("spotify.connect")}</a>
        </>
      ) : (
        <form onSubmit={saveId} className="keys">
          <p className="muted">
            {t("spotify.setup1")}<a href="https://developer.spotify.com/dashboard" target="_blank" rel="noreferrer">developer.spotify.com</a>{t("spotify.setup2")}
            <code>{REDIRECT_URI}</code>{t("spotify.setup3")}
          </p>
          <label>
            Client ID
            <input type="text" autoComplete="off" spellCheck={false} placeholder={t("spotify.idPlaceholder")} value={cid} onChange={(e) => setCid(e.target.value)} />
          </label>
          <button type="submit" className="btn btn-accent" disabled={busy || !cid.trim()}>
            {busy ? <Loader2 size={15} className="spin" /> : null} {t("common.save")}
          </button>
        </form>
      )}
      {err && <p className="muted" role="alert">{err}</p>}
    </section>
  );
}

export default function SettingsDrawer({ open, onClose, mira }) {
  useLang();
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
    config.has_local_tts && t("settings.localTts"),
  ].filter(Boolean);

  return (
    <div className="scrim" onMouseDown={onClose}>
      <aside className="drawer" role="dialog" aria-label={t("top.settings")} onMouseDown={(e) => e.stopPropagation()}>
        <header className="drawer-head">
          <h2>{t("top.settings")}</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label={t("common.close")}><X size={18} /></button>
        </header>

        <LanguageSection />

        {/* İlk kurulumda yapılacak iş bu: hep en üstte (kayıttan sonra yer değiştirirse deneme sonucu kaybolur) */}
        <ProvidersSection onChange={mira.refreshConfig} onTested={mira.setAiProblem} />

        <section>
          <h3>{t("settings.voice")}</h3>
          <div className="voice-row">
            <select value={mira.voice} onChange={(e) => mira.chooseVoice(e.target.value)} aria-label={t("settings.voiceSelect")}>
              {(config.voices || []).map((v) => (
                <option key={v.id} value={v.id}>{v.label}</option>
              ))}
            </select>
            <button type="button" className="btn btn-quiet" onClick={test} disabled={testing}>
              {testing ? <Loader2 size={15} className="spin" /> : <Play size={15} />} {t("settings.listen")}
            </button>
          </div>
          <Toggle label={t("settings.speak")} hint={t("settings.speakHint")} checked={mira.speak} onChange={mira.setSpeak} />
          <Toggle label={t("settings.wake", { name: config.assistant_name })} hint={t("settings.wakeHint")} checked={mira.wakeMode} onChange={mira.toggleWake} />
          <Toggle label={t("settings.liveChat")} hint={t("settings.liveChatHint")} checked={mira.liveChat} onChange={mira.toggleLiveChat} />
          {mira.liveChat && (
            <Toggle label={t("settings.bargeIn")} hint={t("settings.bargeInHint", { name: config.assistant_name })} checked={mira.bargeIn} onChange={mira.toggleBargeIn} />
          )}
          {mira.liveChat && config.has_gemini_tts && (
            <Toggle
              label="Gemini Live"
              hint={
                config.has_gemini_live
                  ? t("settings.geminiLiveHint")
                  : t("settings.geminiLiveUnavailable")
              }
              checked={mira.geminiLive}
              onChange={mira.toggleGeminiLive}
            />
          )}
          {mira.speechSupported && <ClapSection mira={mira} />}
          <Toggle label={t("settings.thinking")} hint={t("settings.thinkingHint")} checked={mira.thinking} onChange={mira.setThinking} />
        </section>

        <ProactiveSection name={config.assistant_name} />
        <MemoriesSection />
        <BackupSection />

        <section>
          <h3>{t("settings.ttsTitle")}</h3>
          <p className="muted">
            {providers.length ? t("settings.ttsActive", { list: providers.join(", ") }) : t("settings.ttsFree")}
            {t("settings.keysNoteBefore")}<code>.env</code>{t("settings.keysNoteAfter")}
          </p>
          <form onSubmit={save} className="keys">
            <label>
              {t("settings.geminiKey")} <a href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer">{t("common.getKey")}</a>
              <input type="password" autoComplete="off" placeholder={config.has_gemini_tts ? t("common.savedPlaceholder") : "AIza…"} value={keys.gemini_api_key} onChange={(e) => setKeys({ ...keys, gemini_api_key: e.target.value })} />
            </label>
            <label>
              {t("settings.elevenKey")}
              <input type="password" autoComplete="off" placeholder={config.has_elevenlabs ? t("common.savedPlaceholder") : "sk_…"} value={keys.elevenlabs_api_key} onChange={(e) => setKeys({ ...keys, elevenlabs_api_key: e.target.value })} />
            </label>
            <label>
              {t("settings.localTtsUrl")}
              <input type="text" placeholder={config.has_local_tts ? t("common.savedPlaceholder") : "http://127.0.0.1:8880/v1/audio/speech"} value={keys.local_tts_url} onChange={(e) => setKeys({ ...keys, local_tts_url: e.target.value })} />
            </label>
            {saveWarn && <p className="muted" role="alert">{saveWarn}</p>}
            <button type="submit" className="btn btn-accent" disabled={saving}>
              {saving ? <Loader2 size={15} className="spin" /> : saved ? <Check size={15} /> : null}
              {saved ? t("common.saved") : t("common.save")}
            </button>
          </form>
        </section>

        <SpotifySection />
        <PluginsSection />
        <McpSection />

        <section>
          <h3>{t("settings.about")}</h3>
          <dl className="about">
            <dt>{t("settings.model")}</dt><dd>{config.model || "—"}</dd>
            <dt>{t("settings.visionModel")}</dt><dd>{config.vision_model || "—"}</dd>
            <dt>{t("settings.security")}</dt><dd>{{ balanced: t("settings.securityBalanced"), safe_only: t("settings.securitySafeOnly"), autonomous: t("settings.securityAutonomous") }[config.security_mode] || config.security_mode}</dd>
            <dt>{t("settings.dataDir")}</dt><dd>{config.data_dir || "—"}</dd>
          </dl>
        </section>
        <UpdateNote />
      </aside>
    </div>
  );
}
