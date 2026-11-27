import { useCallback, useEffect, useRef, useState } from "react";
import { startClapListener } from "./clap.js";
import { createDictation } from "./dictation.js";
import { hudText } from "./hud.js";
import { wakeCommand } from "./wake.js";

// Mira sunucusuyla tüm iletişim: WebSocket sohbeti, ses kuyruğu, mikrofon, telemetri, hafıza.
// Arayüz bileşenleri yalnızca bu kancanın döndürdüğü durum ve eylemleri kullanır.

let seq = 1;
const uid = () => `m${Date.now().toString(36)}${seq++}`;
const HISTORY = 60; // telemetri grafiği için örnek sayısı (5 sn x 60 = 5 dk)

const FALLBACK_VOICES = [
  { id: "tr-TR-EmelNeural", label: "Emel — Türkçe kadın" },
  { id: "tr-TR-AhmetNeural", label: "Ahmet — Türkçe erkek" },
];

const readSetting = (key, fallback) => {
  try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; }
};
const writeSetting = (key, value) => {
  try { localStorage.setItem(key, value); } catch { /* gizli mod */ }
};

export function useMira() {
  const [config, setConfig] = useState({
    assistant_name: "Mira",
    model: "",
    has_api_key: true,
    security_mode: "balanced",
    voices: FALLBACK_VOICES,
  });
  const [connected, setConnected] = useState(false);
  const [phase, setPhase] = useState("idle"); // idle | listening | thinking | writing | working | speaking
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState([]);
  const [status, setStatus] = useState(null);
  const [series, setSeries] = useState({ cpu: [], ram: [] });
  const [memory, setMemory] = useState({ notes: [], reminders: [], routines: [], profiles: [], facts: [] });

  const [voice, setVoice] = useState("tr-TR-EmelNeural");
  const [speak, setSpeak] = useState(true);
  const [thinking, setThinking] = useState(false);
  const [wakeMode, setWakeMode] = useState(false);
  const [listening, setListening] = useState(false);
  const [heard, setHeard] = useState(""); // dinlerken anlık duyulan metin (HUD için)
  const [clapMode, setClapMode] = useState(() => readSetting("mira.clap", "0") === "1");
  const [clapSensitivity, setClapSensitivity] = useState(() => readSetting("mira.clapSensitivity", "medium"));
  const [clapHeard, setClapHeard] = useState(0); // son duyulan alkışın zamanı (ayarlarda geri bildirim)
  const [clapError, setClapError] = useState("");

  const wsRef = useRef(null);
  const activeIdRef = useRef(null);
  const queueRef = useRef([]);
  const playingRef = useRef(null);
  const ctxRef = useRef(null);
  const analyserRef = useRef(null);
  const recRef = useRef(null);
  const wakeRef = useRef(false);
  const dictationRef = useRef(null); // kullanıcı şu an doğrudan konuşuyor mu, ne dedi
  const listenNowRef = useRef(null);
  const speakRef = useRef(true);
  const nameRef = useRef("Mira");
  const busyRef = useRef(false);
  const hudCmdRef = useRef({});
  const hudRef = useRef({ phase: "idle", text: "" });

  useEffect(() => { wakeRef.current = wakeMode; }, [wakeMode]);
  useEffect(() => { speakRef.current = speak; }, [speak]);
  useEffect(() => { nameRef.current = config.assistant_name || "Mira"; }, [config.assistant_name]);
  useEffect(() => { busyRef.current = busy; }, [busy]);

  const patchMsg = useCallback((id, fn) => {
    setMessages((prev) => prev.map((m) => (m.id === id ? fn(m) : m)));
  }, []);

  // ---------- Ses çalma + analiz ----------
  const attachAnalyser = useCallback((el) => {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      if (!ctxRef.current) {
        ctxRef.current = new Ctx();
        const an = ctxRef.current.createAnalyser();
        an.fftSize = 256;
        an.smoothingTimeConstant = 0.8;
        an.connect(ctxRef.current.destination);
        analyserRef.current = an;
      }
      if (ctxRef.current.state === "suspended") ctxRef.current.resume().catch(() => {});
      ctxRef.current.createMediaElementSource(el).connect(analyserRef.current);
    } catch {
      /* analiz olmadan da çalar */
    }
  }, []);

  const playNext = useCallback(() => {
    const next = queueRef.current.shift();
    if (!next) {
      playingRef.current = null;
      setPhase((p) => (p === "speaking" ? (busyRef.current ? "thinking" : "idle") : p));
      return;
    }
    const el = new Audio(next.src);
    playingRef.current = el;
    attachAnalyser(el);
    setPhase("speaking");
    el.onended = () => { if (next.revoke) URL.revokeObjectURL(next.src); playNext(); };
    el.onerror = () => playNext();
    el.play().catch(() => playNext());
  }, [attachAnalyser]);

  const enqueue = useCallback((b64, mime = "audio/mpeg") => {
    if (!b64) return;
    queueRef.current.push({ src: `data:${mime};base64,${b64}` });
    if (!playingRef.current) playNext();
  }, [playNext]);

  const hush = useCallback(() => {
    queueRef.current = [];
    if (playingRef.current) {
      playingRef.current.pause();
      playingRef.current = null;
    }
    setPhase((p) => (p === "speaking" ? (busyRef.current ? "thinking" : "idle") : p));
  }, []);

  // ---------- REST ----------
  const refreshMemory = useCallback(async (withHistory = false) => {
    try {
      const mem = await fetch("/api/memory").then((r) => r.json());
      setMemory({
        notes: mem.notes || [],
        reminders: mem.reminders || [],
        routines: mem.routines || [],
        profiles: mem.profiles || [],
        facts: mem.facts || [],
      });
      if (withHistory) {
        setMessages((mem.messages || []).map((m) => ({ id: uid(), role: m.role, text: m.content, tools: [] })));
      }
    } catch {
      /* sunucu kapalıysa sessizce geç */
    }
  }, []);

  const refreshStatus = useCallback(async () => {
    try {
      const s = await fetch("/api/status").then((r) => r.json());
      setStatus(s);
      setSeries((prev) => ({
        cpu: [...prev.cpu, s.cpu_percent ?? 0].slice(-HISTORY),
        ram: [...prev.ram, s.ram_percent ?? 0].slice(-HISTORY),
      }));
    } catch {
      /* yoksay */
    }
  }, []);

  // ---------- Sohbet ----------
  const send = useCallback((text) => {
    const clean = (text || "").trim();
    const ws = wsRef.current;
    if (!clean || !ws || ws.readyState !== WebSocket.OPEN) return false;
    hush();
    activeIdRef.current = null;
    setMessages((prev) => [...prev, { id: uid(), role: "user", text: clean }]);
    setBusy(true);
    setPhase("thinking");
    ws.send(JSON.stringify({ type: "chat", text: clean, thinking, speak, voice }));
    return true;
  }, [hush, thinking, speak, voice]);

  const sendRef = useRef(send);
  useEffect(() => { sendRef.current = send; }, [send]);

  const cancel = useCallback(() => {
    wsRef.current?.send(JSON.stringify({ type: "cancel" }));
    hush();
  }, [hush]);

  const approve = useCallback((callId, approved) => {
    setMessages((prev) => prev.map((m) => (m.kind === "approval" && m.callId === callId ? { ...m, decision: approved } : m)));
    wsRef.current?.send(JSON.stringify({ type: "approval_response", id: callId, approved }));
  }, []);

  const clear = useCallback(async () => {
    await fetch("/api/clear", { method: "POST" }).catch(() => {});
    setMessages([]);
  }, []);

  useEffect(() => {
    let alive = true;
    let timer = null;

    const ensureAssistant = () => {
      if (!activeIdRef.current) {
        const id = uid();
        activeIdRef.current = id;
        setMessages((prev) => [...prev, { id, role: "assistant", text: "", thought: "", tools: [], streaming: true }]);
      }
      return activeIdRef.current;
    };

    const finishTurn = () => {
      const id = activeIdRef.current;
      if (id) patchMsg(id, (m) => ({ ...m, streaming: false }));
      activeIdRef.current = null;
      setBusy(false);
      if (!playingRef.current && queueRef.current.length === 0) setPhase("idle");
    };

    const note = (text, tone = "info") =>
      setMessages((prev) => [...prev, { id: uid(), role: "note", tone, text }]);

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
        let msg;
        try { msg = JSON.parse(ev.data); } catch { return; }
        switch (msg.type) {
          case "thinking": {
            const id = ensureAssistant();
            patchMsg(id, (m) => ({ ...m, thought: (m.thought || "") + msg.text }));
            break;
          }
          case "token": {
            const id = ensureAssistant();
            if (!playingRef.current) setPhase("writing");
            patchMsg(id, (m) => {
              let prev = m.text || "";
              // Araç çağrısından sonra gelen yeni tur metni öncekine yapışmasın ("Bakıyorum.Tamam")
              if (m.needBreak && prev && !/\s$/.test(prev)) prev += "\n\n";
              return { ...m, text: prev + msg.text, needBreak: false };
            });
            break;
          }
          case "tool_call": {
            const id = ensureAssistant();
            setPhase("working");
            patchMsg(id, (m) => ({
              ...m,
              tools: [...(m.tools || []), { id: msg.id, name: msg.name, args: msg.arguments, state: "running" }],
              needBreak: true,
            }));
            break;
          }
          case "tool_result": {
            let ok = true;
            let detail = "";
            try {
              const r = JSON.parse(msg.result);
              ok = r.ok !== false && !r.rejected_by_user;
              detail = r.error || r.message || r.note || "";
            } catch {
              /* kısaltılmış sonuç JSON olmayabilir */
            }
            setMessages((prev) =>
              prev.map((m) =>
                m.tools?.some((t) => t.id === msg.id)
                  ? { ...m, tools: m.tools.map((t) => (t.id === msg.id ? { ...t, state: ok ? "ok" : "fail", detail } : t)) }
                  : m
              )
            );
            break;
          }
          case "approval_request":
            setPhase("working");
            activeIdRef.current = null; // onaydan sonraki metin kartın altına düşsün
            setMessages((prev) => [
              ...prev,
              { id: uid(), kind: "approval", callId: msg.id, name: msg.name, args: msg.arguments, decision: null },
            ]);
            break;
          case "approval_timeout":
            setMessages((prev) =>
              prev.map((m) => (m.kind === "approval" && m.callId === msg.id && m.decision === null ? { ...m, decision: "timeout" } : m))
            );
            break;
          case "audio":
          case "audio_chunk":
            enqueue(msg.audio_b64, msg.audio_mime || "audio/mpeg");
            break;
          case "done":
            finishTurn();
            refreshMemory(false);
            break;
          case "cancelled":
            finishTurn();
            note("Durduruldu.", "muted");
            break;
          case "hud_command":
            if (msg.action === "hush") hudCmdRef.current.hush?.();
            else if (msg.action === "mic") hudCmdRef.current.toggleMic?.();
            break;
          case "reminder_due":
            note(`Hatırlatma: ${msg.text}`, "reminder");
            if (speakRef.current && msg.audio_b64) enqueue(msg.audio_b64, msg.audio_mime || "audio/mpeg");
            refreshMemory(false);
            break;
          case "error":
            finishTurn();
            note(msg.message || "Bilinmeyen hata", "error");
            break;
          default:
            break;
        }
      };
    };

    connect();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
      wsRef.current?.close();
    };
  }, [enqueue, patchMsg, refreshMemory]);

  // ---------- İlk yükleme + telemetri ----------
  useEffect(() => {
    (async () => {
      try {
        const cfg = await fetch("/api/config").then((r) => r.json());
        setConfig((prev) => ({ ...prev, ...cfg, voices: cfg.voices?.length ? cfg.voices : FALLBACK_VOICES }));
        let saved = null;
        try { saved = localStorage.getItem("mira.voice"); } catch { /* gizli mod */ }
        const ids = new Set((cfg.voices || []).map((v) => v.id));
        setVoice(saved && ids.has(saved) ? saved : cfg.tts_voice || "tr-TR-EmelNeural");
        setThinking(!!cfg.enable_thinking);
        document.title = cfg.assistant_name || "Mira";
      } catch {
        /* yoksay */
      }
      await refreshMemory(true);
      await refreshStatus();
    })();
    // Sekme görünmüyorken ölçüm istenmez; görünür olunca hemen tazelenir
    const t = setInterval(() => { if (!document.hidden) refreshStatus(); }, 5000);
    const onVisible = () => { if (!document.hidden) refreshStatus(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(t);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [refreshMemory, refreshStatus]);

  const chooseVoice = useCallback((id) => {
    setVoice(id);
    try { localStorage.setItem("mira.voice", id); } catch { /* yoksay */ }
  }, []);

  const testVoice = useCallback(async () => {
    hush();
    const resp = await fetch("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: `Merhaba, ben ${nameRef.current}. Sesim böyle.`, voice }),
    }).catch(() => null);
    if (!resp?.ok) return false;
    const url = URL.createObjectURL(await resp.blob());
    queueRef.current.push({ src: url, revoke: true });
    if (!playingRef.current) playNext();
    return true;
  }, [hush, playNext, voice]);

  const saveVoiceKeys = useCallback(async (fields) => {
    // Yalnızca doldurulan alanları gönder: boş alan kayıtlı anahtarı silmesin.
    const body = {};
    for (const [k, v] of Object.entries(fields)) if (v && v.trim()) body[k] = v.trim();
    if (!Object.keys(body).length) return { ok: false };
    const res = await fetch("/api/voice-settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => r.json()).catch(() => ({ ok: false }));
    if (res.ok) {
      setConfig((prev) => ({ ...prev, has_gemini_tts: res.has_gemini_tts, has_elevenlabs: res.has_elevenlabs, has_local_tts: res.has_local_tts, voices: res.voices }));
      chooseVoice(res.default_voice);
    }
    return res;
  }, [chooseVoice]);

  const addRoutine = useCallback(async (name, prompt, triggers) => {
    await fetch("/api/routines", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, prompt, triggers }),
    }).catch(() => {});
    refreshMemory(false);
  }, [refreshMemory]);

  const deleteRoutine = useCallback(async (name) => {
    await fetch(`/api/routines/${encodeURIComponent(name)}`, { method: "DELETE" }).catch(() => {});
    refreshMemory(false);
  }, [refreshMemory]);

  const media = useCallback((action) => {
    fetch(`/api/media/${action}`, { method: "POST" }).catch(() => {});
  }, []);

  // ---------- Mikrofon / "Hey Mira" ----------
  const speechSupported = typeof window !== "undefined" && Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);

  useEffect(() => {
    if (!speechSupported) return undefined;
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const rec = new Rec();
    rec.lang = "tr-TR";
    rec.interimResults = true;
    rec.continuous = true; // kısa bir duraksamada oturum kapanmasın
    recRef.current = rec;
    let disposed = false;

    // "Hey Mira" bekleme arka planda sessizce sürer; arayüz yalnızca kullanıcı konuşurken
    // (mikrofon düğmesi, iki alkış ya da çağrı kelimesinden sonra) "dinliyor" gösterir.
    const hideListening = () => {
      setListening(false);
      setHeard("");
      setPhase((p) => (p === "listening" ? "idle" : p));
    };
    const dictation = createDictation({
      onHeard: setHeard,
      onDone: (said) => {
        hideListening();
        if (said) sendRef.current(said);
        // Gönderilen sözlerin geç gelen parçaları atılsın; arka plan modu onend ile yeniden başlar
        try { rec.abort(); } catch { /* yoksay */ }
      },
    });
    dictationRef.current = dictation;

    rec.onresult = (event) => {
      if (dictation.active) {
        dictation.result(event);
        return;
      }
      if (!wakeRef.current) return;
      const result = event.results[event.results.length - 1];
      const said = result[0].transcript.trim();
      if (!said || !result.isFinal) return;
      const rest = wakeCommand(said, nameRef.current);
      if (rest !== null) listenNowRef.current?.(rest);
    };
    // Tarayıcı oturumu sessizlikte kendisi kapatır: konuşma ya da bekleme sürüyorsa yeniden açılır
    rec.onend = () => {
      dictation.ended();
      setTimeout(() => {
        if (disposed || !(dictation.active || wakeRef.current)) return;
        try { rec.start(); } catch { /* zaten açık */ }
      }, 250);
    };
    rec.onerror = (e) => {
      if (e?.error === "no-speech" || e?.error === "aborted") return;
      if (e?.error === "not-allowed" || e?.error === "service-not-allowed") {
        wakeRef.current = false;
        setWakeMode(false);
      }
      if (dictation.active) {
        dictation.cancel();
        hideListening();
      }
    };
    return () => {
      disposed = true;
      dictation.cancel();
      try { rec.abort(); } catch { /* yoksay */ }
    };
  }, [speechSupported]);

  // Doğrudan dinlemeye geç. seed: çağrı kelimesiyle birlikte söylenmiş kısım
  const listenNow = useCallback((seed = "") => {
    const rec = recRef.current;
    if (!rec) return;
    hush();
    setListening(true);
    setPhase((p) => (p === "idle" || p === "speaking" ? "listening" : p));
    dictationRef.current.start(seed);
    try { rec.start(); } catch { /* arka plan dinlemesi zaten açık */ }
  }, [hush]);

  const toggleMic = useCallback(() => {
    if (dictationRef.current?.active) dictationRef.current.finish();
    else listenNow();
  }, [listenNow]);

  useEffect(() => { listenNowRef.current = listenNow; }, [listenNow]);

  // ---------- İki alkışla uyandırma ----------
  useEffect(() => {
    if (!clapMode || !speechSupported) return undefined;
    setClapError("");
    return startClapListener({
      sensitivity: clapSensitivity,
      onClap: () => setClapHeard(Date.now()),
      onDouble: (beep) => {
        setClapHeard(Date.now());
        // Mira konuşurken kendi sesi tetiklemesin; zaten dinliyorsa yeniden başlatma
        if (playingRef.current || dictationRef.current?.active) return;
        beep();
        listenNowRef.current?.();
      },
      onError: (message) => {
        setClapError(message);
        setClapMode(false);
      },
    });
  }, [clapMode, clapSensitivity, speechSupported]);

  const toggleClap = useCallback((on) => {
    setClapError("");
    setClapMode(on);
    writeSetting("mira.clap", on ? "1" : "0");
  }, []);

  const chooseClapSensitivity = useCallback((value) => {
    setClapSensitivity(value);
    writeSetting("mira.clapSensitivity", value);
  }, []);

  const toggleWake = useCallback((on) => {
    setWakeMode(on);
    wakeRef.current = on;
    const rec = recRef.current;
    if (!rec) return;
    try {
      if (on) rec.start();
      else if (!dictationRef.current?.active) rec.abort();
    } catch { /* yoksay */ }
  }, []);

  // ---------- Masaüstü mini HUD'a durum bildir ----------
  const sendHud = useCallback((level = 0) => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    const { phase: p, text, wake } = hudRef.current;
    ws.send(JSON.stringify({ type: "hud", phase: p, text, level, wake }));
  }, []);

  useEffect(() => { hudCmdRef.current = { hush, toggleMic }; }, [hush, toggleMic]);

  useEffect(() => {
    const text = hudText(phase, heard, messages);
    const prev = hudRef.current;
    if (prev.phase === phase && prev.text === text && prev.wake === wakeMode) return;
    hudRef.current = { phase, text, wake: wakeMode };
    sendHud(0);
  }, [phase, heard, messages, wakeMode, sendHud]);

  // Bağlantı yeniden kurulunca son durumu tekrar gönder
  useEffect(() => { if (connected) sendHud(0); }, [connected, sendHud]);

  // Konuşurken ses seviyesini HUD'daki dalga için ~14 kez/sn gönder
  useEffect(() => {
    if (phase !== "speaking") return undefined;
    const freq = new Uint8Array(128);
    const t = setInterval(() => {
      const an = analyserRef.current;
      let level = 0;
      if (an) {
        an.getByteFrequencyData(freq);
        let sum = 0;
        for (let i = 2; i < 48; i++) sum += freq[i];
        level = Math.min(1, (sum / (46 * 255)) * 1.8);
      }
      sendHud(Number(level.toFixed(3)));
    }, 70);
    return () => clearInterval(t);
  }, [phase, sendHud]);

  return {
    config, connected, phase, busy, messages, status, series, memory,
    voice, speak, thinking, wakeMode, listening, heard, speechSupported, analyserRef,
    send, cancel, approve, clear, hush, toggleMic, toggleWake,
    clapMode, clapSensitivity, clapHeard, clapError, toggleClap, chooseClapSensitivity,
    setSpeak, setThinking, chooseVoice, testVoice, saveVoiceKeys,
    addRoutine, deleteRoutine, media, refreshMemory,
  };
}
