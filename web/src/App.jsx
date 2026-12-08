import React, { useCallback, useEffect, useState } from "react";
import { Activity, Moon, Search, Settings2, Sun, Trash2 } from "lucide-react";
import { useMira } from "./useMira.js";
import Presence from "./components/Presence.jsx";
import Transcript from "./components/Transcript.jsx";
import Composer from "./components/Composer.jsx";
import StatusPanel from "./components/StatusPanel.jsx";
import CommandPalette from "./components/CommandPalette.jsx";
import SettingsDrawer from "./components/SettingsDrawer.jsx";
import StatsDrawer from "./components/StatsDrawer.jsx";
import Notices from "./components/Notices.jsx";

function initialTheme() {
  try {
    const saved = localStorage.getItem("mira.theme");
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    /* yoksay */
  }
  return window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

export default function App() {
  const mira = useMira();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [statsOpen, setStatsOpen] = useState(false);
  const [theme, setTheme] = useState(initialTheme);
  const { hush } = mira;

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("mira.theme", theme); } catch { /* yoksay */ }
  }, [theme]);

  const toggleTheme = useCallback(() => setTheme((t) => (t === "dark" ? "light" : "dark")), []);
  const openSettings = useCallback(() => setSettingsOpen(true), []);
  const openStats = useCallback(() => setStatsOpen(true), []);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      } else if (e.key === "Escape") {
        if (paletteOpen) setPaletteOpen(false);
        else if (settingsOpen) setSettingsOpen(false);
        else if (statsOpen) setStatsOpen(false);
        else hush();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [paletteOpen, settingsOpen, statsOpen, hush]);

  const { config } = mira;

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className={`dot ${mira.connected ? "live" : ""}`} aria-hidden="true" />
          <span className="wordmark">{config.assistant_name}</span>
          <span className={`conn${mira.connected && !mira.config.has_api_key ? " conn-warn" : ""}`}>
            {!mira.connected ? "bağlanıyor…" : mira.config.has_api_key ? "bağlı" : "kurulum gerekli"}
          </span>
        </div>
        <div className="top-actions">
          <button type="button" className="pill" onClick={() => setPaletteOpen(true)} title="Komut paleti (Ctrl+K)">
            {/* ⌘ simgesi Mac'e özgü; Windows'ta arama simgesi daha tanıdık */}
            <Search size={14} /> <span className="hide-sm">Komutlar</span> <kbd className="hide-sm">Ctrl K</kbd>
          </button>
          <button type="button" className="icon-btn" onClick={mira.clear} title="Sohbeti temizle" aria-label="Sohbeti temizle"><Trash2 size={17} /></button>
          <button type="button" className="icon-btn" onClick={toggleTheme} title="Tema" aria-label="Temayı değiştir">
            {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
          </button>
          <button type="button" className="icon-btn" onClick={openStats} title="Durum ve kullanım" aria-label="Durum ve kullanım"><Activity size={17} /></button>
          <button type="button" className="icon-btn" onClick={openSettings} title="Ayarlar" aria-label="Ayarlar"><Settings2 size={17} /></button>
        </div>
      </header>

      <main className="layout">
        <Presence mira={mira} />
        <section className="conversation" aria-label="Sohbet">
          {!config.has_api_key && (
            <div className="banner" role="alert">
              <span>
                <b>Önce bir yapay zekâ anahtarı gir.</b> Claude, OpenAI, Gemini, NVIDIA ya da başka bir sağlayıcı olur; yeniden başlatman gerekmez.
              </span>
              <button type="button" className="btn btn-accent" onClick={openSettings}>Anahtar ekle</button>
            </div>
          )}
          {config.has_api_key && mira.aiProblem && (
            <div className="banner" role="alert">
              <span><b>Yapay zekâ denemesi başarısız.</b> {mira.aiProblem}</span>
              <button type="button" className="btn btn-accent" onClick={openSettings}>Ayarlara git</button>
            </div>
          )}
          {config.has_api_key && <Notices busy={mira.busy} onOpenSettings={openSettings} />}
          <Transcript
            messages={mira.messages}
            name={config.assistant_name}
            onApprove={mira.approve}
            onSuggest={mira.send}
            routines={mira.memory.routines}
          />
          <Composer
            name={config.assistant_name}
            onSend={mira.send}
            onCancel={mira.cancel}
            busy={mira.busy}
            connected={mira.connected}
            listening={mira.listening}
            speechSupported={mira.speechSupported}
            onToggleMic={mira.toggleMic}
          />
        </section>
        <StatusPanel status={mira.status} series={mira.series} memory={mira.memory} />
      </main>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} mira={mira} onOpenSettings={openSettings} onOpenStats={openStats} onToggleTheme={toggleTheme} />
      <SettingsDrawer open={settingsOpen} onClose={() => setSettingsOpen(false)} mira={mira} />
      <StatsDrawer open={statsOpen} onClose={() => setStatsOpen(false)} />
      {mira.screenOn && <div className="screen-glow" aria-hidden="true" />}
    </div>
  );
}
