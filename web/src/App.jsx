import React, { useCallback, useEffect, useRef, useState } from "react";
import TopBar from "./components/TopBar.jsx";
import MiraCore from "./components/MiraCore.jsx";
import ChatPanel from "./components/ChatPanel.jsx";
import TelemetrySidebar from "./components/TelemetrySidebar.jsx";
import NeuralBg from "./components/NeuralBg.jsx";

let msgSeq = 1;
const nextId = () => `m_${Date.now()}_${msgSeq++}`;

const DEFAULT_VOICES = [
  { id: "tr-TR-EmelNeural", label: "Emel — Anadil Türkçe (Önerilen)" },
  { id: "tr-TR-AhmetNeural", label: "Ahmet — Anadil Türkçe Erkek" },
  { id: "en-US-AvaMultilingualNeural", label: "Ava — Çok Dilli Kadın" },
  { id: "en-US-EmmaMultilingualNeural", label: "Emma — Çok Dilli Samimi" },
  { id: "en-US-AndrewMultilingualNeural", label: "Andrew — Çok Dilli Erkek" },
];

export default function App() {
  const [config, setConfig] = useState({
    assistant_name: "Mira",
    model: "nvidia/nemotron-3-ultra-550b-a55b",
    has_api_key: true,
    security_mode: "balanced",
    tts_voice: "tr-TR-EmelNeural",
    voices: DEFAULT_VOICES,
    enable_thinking: false,
  });

  const [connected, setConnected] = useState(false);
  const [voice, setVoice] = useState("tr-TR-EmelNeural");
  const [testingVoice, setTestingVoice] = useState(false);
  const [voiceModalOpen, setVoiceModalOpen] = useState(false);
  const [geminiKeyInput, setGeminiKeyInput] = useState("");
  const [elKeyInput, setElKeyInput] = useState("");
  const [localTtsInput, setLocalTtsInput] = useState("");
  const [savingVoice, setSavingVoice] = useState(false);
  const [speak, setSpeak] = useState(true);
  const [thinking, setThinking] = useState(false);
  const [wakeMode, setWakeMode] = useState(false);
  const [listening, setListening] = useState(false);
  const [reactor, setReactor] = useState({ state: "idle", label: "HAZIR" });

  const [messages, setMessages] = useState([]);
  const [status, setStatus] = useState(null);
  const [reminders, setReminders] = useState([]);
  const [notes, setNotes] = useState([]);
  const [routines, setRoutines] = useState([]);
  const [profiles, setProfiles] = useState([]);

  const wsRef = useRef(null);
  const activeAssistantIdRef = useRef(null);
  const audioQueueRef = useRef([]);
  const playingAudioRef = useRef(null);
  const audioCtxRef = useRef(null);
  const analyserRef = useRef(null);
  const recognitionRef = useRef(null);
  const wakeModeRef = useRef(false);
  const speakRef = useRef(true);
  const assistantNameRef = useRef("Mira");

  useEffect(() => { wakeModeRef.current = wakeMode; }, [wakeMode]);
  useEffect(() => { speakRef.current = speak; }, [speak]);
  useEffect(() => { assistantNameRef.current = config.assistant_name || "Mira"; }, [config.assistant_name]);

  // ---- Doğal Ses Kuyruğu + Canlı Web Audio Görselleştirici ----
  const attachAnalyser = useCallback((audioEl) => {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      if (!audioCtxRef.current) {
        audioCtxRef.current = new AudioCtx();
        const analyser = audioCtxRef.current.createAnalyser();
        analyser.fftSize = 128;
        analyser.connect(audioCtxRef.current.destination);
        analyserRef.current = analyser;
      }
      if (audioCtxRef.current.state === "suspended") {
        audioCtxRef.current.resume().catch(() => {});
      }
      const src = audioCtxRef.current.createMediaElementSource(audioEl);
      src.connect(analyserRef.current);
    } catch {}
  }, []);

  const playNextAudio = useCallback(() => {
    const next = audioQueueRef.current.shift();
    if (!next) {
      playingAudioRef.current = null;
      setReactor((r) => (r.state === "speaking" ? { state: "idle", label: "HAZIR" } : r));
      return;
    }
    const audio = new Audio(`data:${next.mime || "audio/mpeg"};base64,${next.b64}`);
    playingAudioRef.current = audio;
    attachAnalyser(audio);
    setReactor({ state: "speaking", label: "KONUŞUYOR" });
    audio.onended = () => playNextAudio();
    audio.onerror = () => playNextAudio();
    audio.play().catch(() => playNextAudio());
  }, [attachAnalyser]);

  const enqueueAudio = useCallback(
    (b64, mime = "audio/mpeg") => {
      if (!b64) return;
      audioQueueRef.current.push({ b64, mime });
      if (!playingAudioRef.current) playNextAudio();
    },
    [playNextAudio]
  );

  const stopSpeech = useCallback(() => {
    audioQueueRef.current = [];
    if (playingAudioRef.current) {
      playingAudioRef.current.pause();
      playingAudioRef.current = null;
    }
    setReactor((r) => (r.state === "speaking" ? { state: "idle", label: "HAZIR" } : r));
  }, []);

  // ---- Ses Önizleme ----
  const handleTestVoice = async () => {
    setTestingVoice(true);
    stopSpeech();
    try {
      const resp = await fetch("/api/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: `Merhaba, ben ${assistantNameRef.current}. Yeni sesim nasıl geliyor?`,
          voice,
        }),
      });
      if (resp.ok) {
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const audio = new Audio(url);
        playingAudioRef.current = audio;
        setReactor({ state: "speaking", label: "SES TESTİ" });
        audio.onended = () => {
          URL.revokeObjectURL(url);
          playingAudioRef.current = null;
          setReactor({ state: "idle", label: "HAZIR" });
        };
        audio.play().catch(() => {});
      }
    } finally {
      setTestingVoice(false);
    }
  };

  // ---- API Yenileme ----
  const refreshMemory = useCallback(async (loadHistory = false, nameOverride = null) => {
    try {
      const mem = await fetch("/api/memory").then((r) => r.json());
      setReminders(mem.reminders || []);
      setNotes(mem.notes || []);
      setRoutines(mem.routines || []);
      setProfiles(mem.profiles || []);
      if (loadHistory) {
        if (mem.messages && mem.messages.length) {
          setMessages(mem.messages.map((m) => ({ id: nextId(), role: m.role, text: m.content })));
        } else {
          const nm = nameOverride || assistantNameRef.current;
          setMessages([{ id: nextId(), role: "assistant", text: `Merhaba, ben ${nm}.`, isWelcome: true }]);
        }
      }
    } catch {}
  }, []);

  const refreshStatus = useCallback(async () => {
    try {
      const s = await fetch("/api/status").then((r) => r.json());
      setStatus(s);
    } catch {}
  }, []);

  // ---- Prompt Gönder ----
  const sendPrompt = useCallback(
    (text) => {
      const clean = text.trim();
      const ws = wsRef.current;
      if (!clean || !ws || ws.readyState !== WebSocket.OPEN) return;
      stopSpeech();
      activeAssistantIdRef.current = null;
      setMessages((prev) => {
        const base = prev.length === 1 && prev[0].isWelcome ? [] : prev;
        return [...base, { id: nextId(), role: "user", text: clean }];
      });
      setReactor({ state: "thinking", label: "DÜŞÜNÜYOR" });
      ws.send(JSON.stringify({ type: "chat", text: clean, thinking, speak, voice }));
    },
    [stopSpeech, thinking, speak, voice]
  );

  const sendPromptRef = useRef(sendPrompt);
  useEffect(() => { sendPromptRef.current = sendPrompt; }, [sendPrompt]);

  // ---- WebSocket Bağlantısı ----
  useEffect(() => {
    let alive = true;
    let timer = null;

    const ensureAssistantMsg = () => {
      if (!activeAssistantIdRef.current) {
        const id = nextId();
        activeAssistantIdRef.current = id;
        setMessages((prev) => [...prev, { id, role: "assistant", text: "", thinking: "", tools: [] }]);
      }
      return activeAssistantIdRef.current;
    };

    const connect = () => {
      if (!alive) return;
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(`${proto}://${window.location.host}/ws`);
      wsRef.current = ws;

      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        if (alive) timer = setTimeout(connect, 2000);
      };

      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);

        if (msg.type === "thinking") {
          setReactor({ state: "thinking", label: "DÜŞÜNÜYOR" });
          const id = ensureAssistantMsg();
          setMessages((prev) =>
            prev.map((m) => (m.id === id ? { ...m, thinking: (m.thinking || "") + msg.text } : m))
          );
        } else if (msg.type === "token") {
          if (!playingAudioRef.current) setReactor({ state: "thinking", label: "YAZIYOR" });
          const id = ensureAssistantMsg();
          setMessages((prev) =>
            prev.map((m) => (m.id === id ? { ...m, text: (m.text || "") + msg.text } : m))
          );
        } else if (msg.type === "tool_call") {
          setReactor({ state: "thinking", label: "ARAÇ" });
          const id = ensureAssistantMsg();
          setMessages((prev) =>
            prev.map((m) => (m.id === id ? { ...m, tools: [...(m.tools || []), msg.name] } : m))
          );
        } else if (msg.type === "approval_request") {
          setReactor({ state: "thinking", label: "ONAY BEKLİYOR" });
          setMessages((prev) => [
            ...prev,
            { id: nextId(), kind: "approval", callId: msg.id, name: msg.name, arguments: msg.arguments },
          ]);
        } else if (msg.type === "audio" || msg.type === "audio_chunk") {
          enqueueAudio(msg.audio_b64, msg.audio_mime || "audio/mpeg");
        } else if (msg.type === "done") {
          activeAssistantIdRef.current = null;
          if (!playingAudioRef.current && audioQueueRef.current.length === 0) {
            setReactor({ state: "idle", label: "HAZIR" });
          }
          refreshMemory(false);
        } else if (msg.type === "reminder_due") {
          setMessages((prev) => [
            ...prev,
            { id: nextId(), role: "system-note", text: `⏰ Hatırlatma: ${msg.text}` },
          ]);
          if (speakRef.current && msg.audio_b64) enqueueAudio(msg.audio_b64, msg.audio_mime || "audio/mpeg");
          refreshMemory(false);
        } else if (msg.type === "error") {
          activeAssistantIdRef.current = null;
          setMessages((prev) => [...prev, { id: nextId(), role: "system-note", text: `⚠ ${msg.message}` }]);
          setReactor({ state: "idle", label: "HAZIR" });
        }
      };
    };

    connect();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
      wsRef.current?.close();
    };
  }, [enqueueAudio, refreshMemory]);

  // ---- İlk Yükleme & Periyodik Telemetri ----
  useEffect(() => {
    (async () => {
      try {
        const cfg = await fetch("/api/config").then((r) => r.json());
        setConfig((prev) => ({ ...prev, ...cfg, voices: cfg.voices || DEFAULT_VOICES }));
        setVoice(cfg.tts_voice || "en-US-AvaMultilingualNeural");
        setThinking(!!cfg.enable_thinking);
        document.title = `${(cfg.assistant_name || "MIRA").toUpperCase()} — Kişisel AI Asistan`;
        await refreshMemory(true, cfg.assistant_name);
      } catch {}
      await refreshStatus();
    })();
    const id = setInterval(refreshStatus, 4000);
    return () => clearInterval(id);
  }, [refreshMemory, refreshStatus]);

  // ---- Mikrofon & "Hey Mira" ----
  const speechSupported =
    typeof window !== "undefined" && Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);

  useEffect(() => {
    if (!speechSupported) return;
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const rec = new SpeechRec();
    rec.lang = "tr-TR";
    rec.interimResults = false;
    recognitionRef.current = rec;

    rec.onstart = () => {
      setListening(true);
      setReactor({
        state: "listening",
        label: wakeModeRef.current ? `HEY ${assistantNameRef.current.toUpperCase()}` : "DİNLİYOR",
      });
    };

    rec.onresult = (event) => {
      const transcript = event.results[event.results.length - 1][0].transcript.trim();
      if (!transcript) return;
      if (wakeModeRef.current) {
        const wake = assistantNameRef.current.toLowerCase();
        const lower = transcript.toLowerCase();
        if (lower.includes(`hey ${wake}`) || lower.startsWith(wake)) {
          const cleaned = transcript.replace(new RegExp(`(hey\\s+)?${wake}[,\\s]*`, "i"), "").trim();
          sendPromptRef.current(cleaned || "Merhaba");
        }
      } else {
        sendPromptRef.current(transcript);
      }
    };

    rec.onend = () => {
      setListening(false);
      if (wakeModeRef.current) {
        setTimeout(() => { try { rec.start(); } catch {} }, 300);
      } else {
        setReactor((r) => (r.state === "listening" ? { state: "idle", label: "HAZIR" } : r));
      }
    };

    rec.onerror = () => {
      setListening(false);
      setReactor((r) => (r.state === "listening" ? { state: "idle", label: "HAZIR" } : r));
    };

    return () => { try { rec.stop(); } catch {} };
  }, [speechSupported]);

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") stopSpeech(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [stopSpeech]);

  const handleToggleMic = () => {
    const rec = recognitionRef.current;
    if (!rec) return;
    if (listening) {
      setWakeMode(false);
      rec.stop();
    } else {
      stopSpeech();
      rec.continuous = wakeMode;
      try { rec.start(); } catch {}
    }
  };

  const handleToggleWake = (enabled) => {
    setWakeMode(enabled);
    const rec = recognitionRef.current;
    if (!rec) return;
    rec.continuous = enabled;
    try {
      if (enabled) rec.start();
      else rec.stop();
    } catch {}
  };

  const handleApprove = (callId, approved) => {
    setMessages((prev) => prev.map((m) => (m.callId === callId ? { ...m, decision: approved } : m)));
    wsRef.current?.send(JSON.stringify({ type: "approval_response", id: callId, approved }));
  };

  const handleClear = async () => {
    await fetch("/api/clear", { method: "POST" });
    setMessages([{ id: nextId(), role: "assistant", text: `Merhaba, ben ${config.assistant_name}.`, isWelcome: true }]);
  };

  const handleAddRoutine = async (name, prompt) => {
    await fetch("/api/routines", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, prompt }),
    });
    await refreshMemory(false);
  };

  const handleMediaAction = async (action) => {
    await fetch(`/api/media/${action}`, { method: "POST" });
  };

  const handleLaunchProfile = async (name) => {
    sendPrompt(`'${name}' çalışma profilini başlat.`);
  };

  const handleSaveVoiceSettings = async (e) => {
    e.preventDefault();
    setSavingVoice(true);
    try {
      const res = await fetch("/api/voice-settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          gemini_api_key: geminiKeyInput.trim(),
          elevenlabs_api_key: elKeyInput.trim(),
          local_tts_url: localTtsInput.trim(),
        }),
      }).then((r) => r.json());
      if (res.ok) {
        setConfig((prev) => ({
          ...prev,
          has_gemini_tts: res.has_gemini_tts,
          has_elevenlabs: res.has_elevenlabs,
          has_local_tts: res.has_local_tts,
          voices: res.voices,
        }));
        setVoice(res.default_voice);
        setVoiceModalOpen(false);
      }
    } finally {
      setSavingVoice(false);
    }
  };

  return (
    <div className="app-shell">
      <NeuralBg reactorState={reactor.state} />
      <div className="aurora aurora-1" />
      <div className="aurora aurora-2" />

      <TopBar
        assistantName={config.assistant_name}
        connected={connected}
        model={config.model}
        securityMode={config.security_mode}
        voice={voice}
        voices={config.voices || DEFAULT_VOICES}
        setVoice={setVoice}
        onTestVoice={handleTestVoice}
        onOpenVoiceModal={() => setVoiceModalOpen(true)}
        hasElevenLabs={!!(config.has_gemini_tts || config.has_elevenlabs || config.has_local_tts)}
        testingVoice={testingVoice}
        speak={speak}
        setSpeak={setSpeak}
        thinking={thinking}
        setThinking={setThinking}
        wakeMode={wakeMode}
        onToggleWake={handleToggleWake}
        isSpeaking={reactor.state === "speaking"}
        onMute={stopSpeech}
        onClear={handleClear}
      />

      {!config.has_api_key && (
        <div className="banner">
          <strong>NVIDIA_API_KEY tanımlı değil.</strong> Proje klasöründeki <code>.env</code> dosyasına ücretsiz anahtarını yazıp sunucuyu yeniden başlat.
        </div>
      )}

      <main className="hud-layout">
        <MiraCore
          reactorState={reactor.state}
          reactorLabel={reactor.label}
          listening={listening}
          speechSupported={speechSupported}
          routines={routines}
          profiles={profiles}
          analyserRef={analyserRef}
          onToggleMic={handleToggleMic}
          onRunPrompt={sendPrompt}
          onAddRoutine={handleAddRoutine}
          onLaunchProfile={handleLaunchProfile}
          onMediaAction={handleMediaAction}
        />

        <ChatPanel
          assistantName={config.assistant_name}
          messages={messages}
          listening={listening}
          onSend={sendPrompt}
          onApprove={handleApprove}
          onToggleMic={handleToggleMic}
        />

        <TelemetrySidebar status={status} reminders={reminders} notes={notes} />
      </main>

      {voiceModalOpen && (
        <div className="modal-backdrop" onClick={() => setVoiceModalOpen(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h3>Gerçek İnsan Sesi Stüdyosu</h3>
            <p className="modal-desc">
              Robotik olmayan, gerçek Türk insanı gibi konuşan ses için aşağıdakilerden <strong>birini</strong> eklemen yeterli (hepsi yerel <code>.env</code> dosyana kaydedilir):
            </p>
            <form onSubmit={handleSaveVoiceSettings} className="modal-form">
              <label className="field-label">
                1. Gemini 2.5 Flash TTS <span>(Önerilen · Ücretsiz · <a href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer">Anahtar Al</a>)</span>
              </label>
              <input
                type="password"
                placeholder="AIza... (Google AI Studio ücretsiz anahtarı)"
                value={geminiKeyInput}
                onChange={(e) => setGeminiKeyInput(e.target.value)}
              />

              <label className="field-label">
                2. ElevenLabs <span>(Sinema kalitesi · <a href="https://elevenlabs.io" target="_blank" rel="noreferrer">Ücretsiz 10K</a>)</span>
              </label>
              <input
                type="password"
                placeholder="sk_... (ElevenLabs API anahtarı)"
                value={elKeyInput}
                onChange={(e) => setElKeyInput(e.target.value)}
              />

              <label className="field-label">
                3. Yerel Açık Kaynak TTS URL <span>(FreyaTTS / Chatterbox)</span>
              </label>
              <input
                type="text"
                placeholder="http://127.0.0.1:8880/v1/audio/speech"
                value={localTtsInput}
                onChange={(e) => setLocalTtsInput(e.target.value)}
              />

              <div className="modal-actions">
                <button type="button" className="btn-ghost" onClick={() => setVoiceModalOpen(false)}>
                  İptal
                </button>
                <button type="submit" className="btn-primary" disabled={savingVoice}>
                  {savingVoice ? "Kaydediliyor..." : "Kaydet & Aktif Et"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
