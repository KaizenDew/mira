import { useCallback, useEffect, useRef, useState } from "react";
import { startClapListener } from "./clap.js";
import { createBargeInDetector, createConversation, isEndPhrase } from "./conversation.js";
import { createDictation } from "./dictation.js";
import { hudText } from "./hud.js";
import { getLang, getLocale, t } from "./i18n.js";
import { createChunker, createPcmPlayer } from "./live.js";
import { startMicMeter } from "./mic.js";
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
  // Canlı sohbet: cevaptan sonra kendiliğinden yeniden dinler (bkz. conversation.js)
  const [liveChat, setLiveChat] = useState(() => readSetting("mira.liveChat", "1") === "1");
  const [bargeIn, setBargeIn] = useState(() => readSetting("mira.bargeIn", "1") === "1");
  const [conversing, setConversing] = useState(false);
  // Gemini Live: açıksa ve kullanılabiliyorsa canlı sohbet Gemini ile yapılır, değilse ücretsiz sisteme döner
  const [geminiLive, setGeminiLive] = useState(() => readSetting("mira.geminiLive", "1") === "1");
  const [liveState, setLiveState] = useState("off"); // off | connecting | on
  const [screenOn, setScreenOn] = useState(false); // Gemini Live ekranı canlı görüyor mu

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
  const convRef = useRef(null);
  if (!convRef.current) convRef.current = createConversation({ name: () => nameRef.current });
  const liveChatRef = useRef(liveChat);
  const bargeInRef = useRef(bargeIn);
  const barginMicRef = useRef(null);
  const geminiLiveRef = useRef(geminiLive);
  const configRef = useRef(null);
  const liveBlockedUntilRef = useRef(0);
  const liveRef = useRef({ active: false, ready: false, mic: null, player: null, chunker: null, seed: "", heardId: null, heardText: "", idleTimer: null, endAfterReply: false, prevAnalyser: null });
  const startLiveRef = useRef(null);
  const stopLiveRef = useRef(null);
  const liveEventRef = useRef(null);
  const micLevelRef = useRef(0); // canlı sohbette mikrofon düzeyi (küre için, 0..1)

  useEffect(() => { wakeRef.current = wakeMode; }, [wakeMode]);
  useEffect(() => { speakRef.current = speak; }, [speak]);
  useEffect(() => { nameRef.current = config.assistant_name || "Mira"; }, [config.assistant_name]);
  useEffect(() => { busyRef.current = busy; }, [busy]);
  useEffect(() => { liveChatRef.current = liveChat; }, [liveChat]);
  useEffect(() => { bargeInRef.current = bargeIn; }, [bargeIn]);
  useEffect(() => { geminiLiveRef.current = geminiLive; }, [geminiLive]);
  useEffect(() => { configRef.current = config; }, [config]);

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

  const hushAudio = useCallback(() => {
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
  const send = useCallback((text, images) => {
    const clean = (text || "").trim();
    const pics = Array.isArray(images) ? images : [];
    const ws = wsRef.current;
    if ((!clean && !pics.length) || !ws || ws.readyState !== WebSocket.OPEN) return false;
    hushAudio();
    activeIdRef.current = null;
    setMessages((prev) => [...prev, { id: uid(), role: "user", text: clean, images: pics }]);
    setBusy(true);
    setPhase("thinking");
    ws.send(JSON.stringify({ type: "chat", text: clean, thinking, speak, voice, lang: getLang(), ...(pics.length ? { images: pics } : {}) }));
    return true;
  }, [hushAudio, thinking, speak, voice]);

  const sendRef = useRef(send);
  useEffect(() => { sendRef.current = send; }, [send]);

  const cancel = useCallback(() => {
    wsRef.current?.send(JSON.stringify({ type: "cancel" }));
    hushAudio();
  }, [hushAudio]);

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
      // Araya girilip cevap iptal edildiyse kullanıcı zaten konuşuyordur
      if (!playingRef.current && queueRef.current.length === 0) setPhase(dictationRef.current?.active ? "listening" : "idle");
    };

    const note = (text, tone = "info") =>
      setMessages((prev) => [...prev, { id: uid(), role: "note", tone, text }]);

    const connect = () => {
      if (!alive) return;
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(`${proto}://${window.location.host}/ws`);
      wsRef.current = ws;
      ws.onopen = () => {
        setConnected(true);
        ws.send(JSON.stringify({ type: "hello", client: "web" }));
      };
      ws.onclose = () => {
        setConnected(false);
        if (alive) timer = setTimeout(connect, 2000);
      };
      ws.onmessage = (ev) => {
        let msg;
        try { msg = JSON.parse(ev.data); } catch { return; }
        if (msg.type?.startsWith("live_")) {
          liveEventRef.current?.(msg);
          return;
        }
        switch (msg.type) {
          case "thinking": {
            const id = ensureAssistant();
            patchMsg(id, (m) => ({ ...m, thought: (m.thought || "") + msg.text }));
            break;
          }
          case "token": {
            const id = ensureAssistant();
            if (!playingRef.current && !liveRef.current.active) setPhase("writing");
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
            clearTimeout(liveRef.current.idleTimer);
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
            clearTimeout(liveRef.current.idleTimer);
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
            note(t("note.stopped"), "muted");
            break;
          case "hud_command":
            if (msg.action === "hush") hudCmdRef.current.hush?.();
            else if (msg.action === "mic") hudCmdRef.current.toggleMic?.();
            break;
          case "proactive":
          case "interject":
          case "handoff":
            note(msg.type === "handoff" ? t("note.handoff", { text: msg.text }) : msg.text, msg.type === "interject" ? "interject" : "reminder");
            if (speakRef.current && msg.audio_b64) enqueue(msg.audio_b64, msg.audio_mime || "audio/mpeg");
            break;
          case "browse_status":
            note(msg.text, "muted");
            break;
          case "voice_notice":
            note(msg.text, "info");
            break;
          case "phone_open":
            break;
          case "reminder_due":
            note(t("note.reminder", { text: msg.text }), "reminder");
            if (speakRef.current && msg.audio_b64) enqueue(msg.audio_b64, msg.audio_mime || "audio/mpeg");
            refreshMemory(false);
            break;
          case "error":
            finishTurn();
            note(msg.message || t("note.unknownError"), "error");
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

  // Ayarlar'da denenen sağlayıcı çalışmadıysa ana ekranda da görünsün (anahtar kayıtlı olsa bile)
  const [aiProblem, setAiProblem] = useState("");

  // Anahtar girilince "kurulum gerekli" uyarısı yeniden başlatmadan kalksın diye.
  const refreshConfig = useCallback(async () => {
    try {
      const cfg = await fetch("/api/config").then((r) => r.json());
      setConfig((prev) => ({ ...prev, ...cfg, voices: cfg.voices?.length ? cfg.voices : prev.voices }));
    } catch {
      /* yoksay */
    }
  }, []);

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
    hushAudio();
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
  }, [hushAudio, playNext, voice]);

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
    rec.lang = getLocale(); // arayüz dili: tr-TR ya da en-US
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
        const decision = convRef.current.heard(said);
        if (decision === "send") sendRef.current(said);
        else if (decision === "listen") setTimeout(() => listenNowRef.current?.("", { continuing: true }), 300);
        else if (decision === "end") endConversationRef.current?.();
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
  const listenNow = useCallback((seed = "", { continuing = false } = {}) => {
    if (liveRef.current.active) return; // Gemini Live zaten dinliyor
    const cfg = configRef.current;
    if (liveBlockedUntilRef.current && Date.now() > liveBlockedUntilRef.current) {
      liveBlockedUntilRef.current = 0;
      fetch("/api/config").then((r) => r.json()).then((c) => setConfig((prev) => ({ ...prev, has_gemini_live: Boolean(c.has_gemini_live) }))).catch(() => {});
    }
    if (!continuing && liveChatRef.current && geminiLiveRef.current && cfg?.has_gemini_live && Date.now() > liveBlockedUntilRef.current) {
      if (startLiveRef.current?.(seed)) return;
    }
    const rec = recRef.current;
    if (!rec) return;
    hushAudio();
    if (!continuing && liveChatRef.current && !convRef.current.active) startConversationRef.current?.();
    setListening(true);
    setPhase((p) => (p === "idle" || p === "speaking" ? "listening" : p));
    dictationRef.current.start(seed);
    try { rec.start(); } catch { /* arka plan dinlemesi zaten açık */ }
  }, [hushAudio]);

  const toggleMic = useCallback(() => {
    if (liveRef.current.active) { endConversationRef.current?.(); return; }
    if (dictationRef.current?.active) dictationRef.current.finish();
    else listenNow();
  }, [listenNow]);

  useEffect(() => { listenNowRef.current = listenNow; }, [listenNow]);

  // ---------- Canlı sohbet ----------
  const startConversationRef = useRef(null);
  const endConversationRef = useRef(null);

  const stopBargeInMic = useCallback(() => {
    barginMicRef.current?.stop();
    barginMicRef.current = null;
  }, []);

  const startBargeInMic = useCallback(() => {
    if (barginMicRef.current || !bargeInRef.current) return;
    const detector = createBargeInDetector();
    let wasSpeaking = false;
    barginMicRef.current = startMicMeter({
      onFrame: (frame) => {
        const speaking = Boolean(playingRef.current);
        if (!speaking) {
          if (wasSpeaking) detector.reset();
          wasSpeaking = false;
          return;
        }
        wasSpeaking = true;
        if (!detector.push(frame) || !convRef.current.active) return;
        // Kullanıcı Mira konuşurken konuştu: sus, cevap hâlâ üretiliyorsa iptal et, dinle
        if (busyRef.current) wsRef.current?.send(JSON.stringify({ type: "cancel" }));
        convRef.current.interrupted();
        listenNowRef.current?.("", { continuing: true });
      },
      onError: () => { barginMicRef.current = null; },
    });
  }, []);

  const startConversation = useCallback(() => {
    convRef.current.start();
    setConversing(true);
    startBargeInMic();
  }, [startBargeInMic]);

  const endConversation = useCallback(() => {
    stopLiveRef.current?.();
    if (!convRef.current.active && !barginMicRef.current) { setConversing(false); return; }
    convRef.current.stop();
    setConversing(false);
    stopBargeInMic();
  }, [stopBargeInMic]);

  useEffect(() => { startConversationRef.current = startConversation; }, [startConversation]);
  useEffect(() => { endConversationRef.current = endConversation; }, [endConversation]);
  useEffect(() => () => stopBargeInMic(), [stopBargeInMic]);

  // ---------- Gemini Live ----------
  const addNote = useCallback((text, tone = "info") => {
    setMessages((prev) => [...prev, { id: uid(), role: "note", tone, text }]);
  }, []);

  const finishLiveReply = useCallback(() => {
    const id = activeIdRef.current;
    if (id) patchMsg(id, (m) => ({ ...m, streaming: false }));
    activeIdRef.current = null;
  }, [patchMsg]);

  const stopLive = useCallback(({ sendStop = true } = {}) => {
    const L = liveRef.current;
    if (!L.active) return;
    const ws = wsRef.current;
    if (sendStop && ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "live_stop" }));
    clearTimeout(L.idleTimer);
    clearTimeout(L.endTimer);
    micLevelRef.current = 0;
    L.mic?.stop();
    L.player?.close();
    analyserRef.current = L.prevAnalyser;
    Object.assign(L, { active: false, ready: false, mic: null, player: null, chunker: null, heardId: null, heardText: "", endAfterReply: false });
    finishLiveReply();
    setLiveState("off");
    setScreenOn(false);
    setListening(false);
    setHeard("");
    setPhase("idle");
  }, [finishLiveReply]);

  // Uzun sessizlikte canlı sohbet kendiliğinden kapanır (mikrofon boşuna açık kalmasın)
  const armLiveIdle = useCallback(() => {
    const L = liveRef.current;
    clearTimeout(L.idleTimer);
    L.idleTimer = setTimeout(() => {
      if (liveRef.current.active && !liveRef.current.player?.playing) endConversationRef.current?.();
    }, 30000);
  }, []);

  const startLive = useCallback((seed = "") => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    const L = liveRef.current;
    if (L.active) return true;
    hushAudio();
    let player;
    try {
      player = createPcmPlayer({
        onPlaying: (on) => {
          if (!liveRef.current.active) return;
          setPhase(on ? "speaking" : "listening");
          if (!on) {
            if (liveRef.current.endAfterReply) endConversationRef.current?.();
            else armLiveIdle();
          }
        },
      });
    } catch {
      return false; // ses çalınamıyor: ücretsiz sisteme bırak
    }
    Object.assign(L, { active: true, ready: false, seed, heardId: null, heardText: "", endAfterReply: false, player, prevAnalyser: analyserRef.current });
    analyserRef.current = player.analyser;
    // Bağlantı ~3-4 sn sürer: bu sırada söylenenler biriktirilip hazır olunca gönderilir (en fazla 8 sn)
    L.pending = [];
    L.chunker = createChunker((b64) => {
      const cur = liveRef.current;
      const sock = wsRef.current;
      if (cur.ready && sock?.readyState === WebSocket.OPEN) sock.send(JSON.stringify({ type: "live_audio", data: b64 }));
      else if (cur.pending.length < 80) cur.pending.push(b64);
    });
    L.mic = startMicMeter({
      pcm: true,
      sampleRate: 16000, // Gemini Live 16 kHz bekler; tarayıcı kaliteli dönüştürür
      noiseSuppression: true,
      autoGainControl: true,
      onFrame: (frame, rate) => {
        micLevelRef.current = micLevelRef.current * 0.8 + (frame.rms || 0) * 0.2;
        if (frame.samples) liveRef.current.chunker?.push(frame.samples, rate);
      },
      onError: (message) => {
        addNote(message, "error");
        endConversationRef.current?.();
      },
    });
    setConversing(true);
    setLiveState("connecting");
    setListening(true);
    setPhase("listening");
    ws.send(JSON.stringify({ type: "live_start", voice }));
    return true;
  }, [addNote, armLiveIdle, hushAudio, voice]);

  useEffect(() => { startLiveRef.current = startLive; }, [startLive]);
  useEffect(() => { stopLiveRef.current = stopLive; }, [stopLive]);

  useEffect(() => {
    liveEventRef.current = (msg) => {
      const L = liveRef.current;
      switch (msg.type) {
        case "live_ready": {
          if (!L.active) return;
          L.ready = true;
          setLiveState("on");
          for (const b64 of L.pending || []) wsRef.current?.send(JSON.stringify({ type: "live_audio", data: b64 }));
          L.pending = [];
          if (L.seed) {
            // "Hey Mira, ışıkları aç" gibi çağrıyla birlikte söylenen kısım
            setMessages((prev) => [...prev, { id: uid(), role: "user", text: L.seed }]);
            L.heardText = L.seed;
            wsRef.current?.send(JSON.stringify({ type: "chat", text: L.seed, lang: getLang() }));
            L.seed = "";
          }
          armLiveIdle();
          break;
        }
        case "live_audio":
          if (!L.active) return;
          clearTimeout(L.idleTimer);
          L.player?.enqueue(msg.data);
          break;
        case "live_heard": {
          if (!L.active) return;
          // Duyulan söz süreyi uzatmaz: kalabalıkta hep biri konuşur ve sohbet hiç kapanmıyordu.
          // Süre yalnızca Mira konuşunca yenilenir (live_audio / cevap bitişi).
          // Gemini sesi çalınandan hızlı üretir: üretim bitmişken konuşulursa "interrupted" gelmez,
          // ama hoparlörde eski cevap sürer. Kullanıcı duyulduğu an yerel ses de susar.
          if (L.player?.playing) {
            L.player.stop();
            finishLiveReply();
            L.endAfterReply = false;
          }
          L.heardText += msg.text;
          if (!L.heardId) {
            finishLiveReply();
            const id = uid();
            L.heardId = id;
            setMessages((prev) => [...prev, { id, role: "user", text: msg.text.trim() }]);
          } else {
            const id = L.heardId;
            const text = L.heardText.trim();
            setMessages((prev) => prev.map((m) => (m.id === id ? { ...m, text } : m)));
          }
          setHeard(L.heardText.trim());
          break;
        }
        case "live_screen":
          setScreenOn(Boolean(msg.on));
          if (!msg.on && msg.reason === "timeout") addNote(t("note.screenTimeout"), "muted");
          if (!msg.on && msg.reason === "error") addNote(t("note.screenError"), "error");
          break;
        case "live_end_requested":
          // Gemini vedalaştığını anladı: veda cümlesi çalınıp bitince kapanır; ses hiç gelmezse kısa süre sonra
          L.endAfterReply = true;
          clearTimeout(L.idleTimer);
          clearTimeout(L.endTimer);
          L.endTimer = setTimeout(() => {
            if (liveRef.current.active && !liveRef.current.player?.playing) endConversationRef.current?.();
          }, 2500);
          break;
        case "live_interrupted":
          L.player?.stop();
          finishLiveReply();
          L.heardId = null;
          L.heardText = "";
          break;
        case "live_turn_done": {
          finishLiveReply();
          if (!L.player?.playing) setPhase("listening");
          const said = L.heardText;
          L.heardId = null;
          L.heardText = "";
          setHeard("");
          if (isEndPhrase(said, nameRef.current)) {
            // Vedalaşma cevabı bitince kapanır
            L.endAfterReply = true;
            if (!L.player?.playing) endConversationRef.current?.();
          } else {
            armLiveIdle();
          }
          refreshMemory(false);
          break;
        }
        case "live_ended": {
          const wasActive = L.active;
          const pendingSeed = L.ready ? "" : L.seed;
          stopLive({ sendStop: false });
          if (!wasActive) return;
          if (msg.fallback) {
            // Kota dolu ya da bağlantı yok: bir süre denenmez, ücretsiz canlı sohbet devralır
            liveBlockedUntilRef.current = Date.now() + 10 * 60 * 1000;
            setConfig((prev) => ({ ...prev, has_gemini_live: false }));
            addNote(t("note.liveUnavailable"), "muted");
            startConversationRef.current?.();
            if (pendingSeed && convRef.current.heard(pendingSeed) === "send") sendRef.current(pendingSeed);
            else listenNowRef.current?.("", { continuing: true });
          } else {
            endConversationRef.current?.();
          }
          break;
        }
        default:
          break;
      }
    };
  }, [addNote, armLiveIdle, finishLiveReply, refreshMemory, stopLive]);

  // Bağlantı koparsa canlı oturum da biter (sunucu tarafı oturumu zaten kapatır)
  useEffect(() => {
    if (connected || !liveRef.current.active) return;
    stopLive({ sendStop: false });
    endConversationRef.current?.();
  }, [connected, stopLive]);

  // HUD düğmesi: ekranı göster / bırak (sesle "ekranıma bak" demekle aynı)
  const toggleScreen = useCallback((on) => {
    const ws = wsRef.current;
    if (!liveRef.current.active || ws?.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ type: "live_screen", on }));
  }, []);

  const toggleGeminiLive = useCallback((on) => {
    setGeminiLive(on);
    geminiLiveRef.current = on;
    writeSetting("mira.geminiLive", on ? "1" : "0");
    if (!on && liveRef.current.active) endConversationRef.current?.();
  }, []);

  // Cevap bitti ve ses sustu: sohbet sürüyorsa yeniden dinle
  useEffect(() => {
    if (phase !== "idle" || busy || !convRef.current.active || dictationRef.current?.active) return undefined;
    if (convRef.current.replyFinished() !== "listen") return undefined;
    const t = setTimeout(() => listenNowRef.current?.("", { continuing: true }), 350);
    return () => clearTimeout(t);
  }, [phase, busy]);

  // Dışarıdan susturma (Esc, Sustur düğmesi, masaüstü HUD) sohbeti de bitirir
  const hush = useCallback(() => {
    endConversation();
    if (dictationRef.current?.active) {
      dictationRef.current.cancel();
      setListening(false);
      setHeard("");
      setPhase((p) => (p === "listening" ? "idle" : p));
      try { recRef.current?.abort(); } catch { /* "Hey Mira" açıksa onend yeniden başlatır */ }
    }
    hushAudio();
  }, [endConversation, hushAudio]);

  const toggleLiveChat = useCallback((on) => {
    setLiveChat(on);
    liveChatRef.current = on;
    writeSetting("mira.liveChat", on ? "1" : "0");
    if (!on) endConversation();
  }, [endConversation]);

  const toggleBargeIn = useCallback((on) => {
    setBargeIn(on);
    bargeInRef.current = on;
    writeSetting("mira.bargeIn", on ? "1" : "0");
    if (!on) stopBargeInMic();
    else if (convRef.current.active) startBargeInMic();
  }, [startBargeInMic, stopBargeInMic]);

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
    voice, speak, thinking, wakeMode, listening, heard, speechSupported, analyserRef, micLevelRef,
    send, cancel, approve, clear, hush, toggleMic, toggleWake,
    clapMode, clapSensitivity, clapHeard, clapError, toggleClap, chooseClapSensitivity,
    liveChat, bargeIn, conversing, toggleLiveChat, toggleBargeIn, endConversation: hush,
    geminiLive, liveState, toggleGeminiLive, screenOn, toggleScreen,
    setSpeak, setThinking, chooseVoice, testVoice, saveVoiceKeys,
    addRoutine, deleteRoutine, media, refreshMemory, refreshConfig, aiProblem, setAiProblem,
  };
}
