const $ = (id) => document.getElementById(id);

const state = {
  ws: null,
  assistantName: "Mira",
  currentMsgEl: null,
  currentTextEl: null,
  currentRawText: "",
  currentThinkEl: null,
  recognition: null,
  listening: false,
  wakeMode: false,
  audioQueue: [],
  playingAudio: null,
};

function escapeHtml(str) {
  return str
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function renderMarkdown(raw) {
  let html = escapeHtml(raw);
  html = html.replace(/```(?:\w+)?\n([\s\S]*?)```/g, (_, code) => `<pre><code>${code}</code></pre>`);
  html = html.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  html = html.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  return html;
}

function setReactor(mode, label) {
  const r = $("reactor");
  r.dataset.state = mode;
  $("core-state").textContent = label || mode.toUpperCase();
}

function scrollChat() {
  const box = $("messages");
  box.scrollTop = box.scrollHeight;
}

function addMessage(role, text) {
  const el = document.createElement("div");
  el.className = `msg ${role}`;
  if (role === "assistant") {
    el.innerHTML = renderMarkdown(text);
  } else {
    el.textContent = text;
  }
  $("messages").appendChild(el);
  scrollChat();
  return el;
}

function ensureAssistantBubble() {
  if (!state.currentMsgEl) {
    const el = document.createElement("div");
    el.className = "msg assistant";
    const toolsWrap = document.createElement("div");
    toolsWrap.className = "tools-wrap";
    const textEl = document.createElement("div");
    textEl.className = "text-wrap";
    el.appendChild(toolsWrap);
    el.appendChild(textEl);
    $("messages").appendChild(el);
    state.currentMsgEl = el;
    state.currentTextEl = textEl;
    state.currentRawText = "";
    state.currentThinkEl = null;
  }
  return state.currentMsgEl;
}

function addApprovalCard(id, name, argsStr) {
  const card = document.createElement("div");
  card.className = "approval-card";
  card.innerHTML = `
    <div><strong>Onay Gerekiyor:</strong> <code>${escapeHtml(name)}</code></div>
    <pre></pre>
    <div class="approval-actions">
      <button class="btn-allow">İzin Ver</button>
      <button class="btn-deny">Reddet</button>
    </div>
  `;
  card.querySelector("pre").textContent = argsStr || "{}";

  const respond = (approved) => {
    card.querySelectorAll("button").forEach((b) => (b.disabled = true));
    card.querySelector(".approval-actions").innerHTML = approved
      ? `<span style="color:var(--emerald)">Onaylandı</span>`
      : `<span style="color:var(--rose)">Reddedildi</span>`;
    state.ws?.send(JSON.stringify({ type: "approval_response", id, approved }));
  };

  card.querySelector(".btn-allow").onclick = () => respond(true);
  card.querySelector(".btn-deny").onclick = () => respond(false);
  $("messages").appendChild(card);
  scrollChat();
}

// ---- Cümle Bazlı Ses Kuyruğu (Streaming TTS) ----
function stopSpeech() {
  state.audioQueue = [];
  if (state.playingAudio) {
    state.playingAudio.pause();
    state.playingAudio = null;
  }
  if ($("reactor").dataset.state === "speaking") {
    setReactor("idle", "HAZIR");
  }
}

function enqueueAudioB64(b64) {
  if (!b64) return;
  state.audioQueue.push(b64);
  if (!state.playingAudio) {
    playNextAudio();
  }
}

function playNextAudio() {
  const next = state.audioQueue.shift();
  if (!next) {
    state.playingAudio = null;
    if ($("reactor").dataset.state === "speaking") setReactor("idle", "HAZIR");
    return;
  }
  const audio = new Audio(`data:audio/mpeg;base64,${next}`);
  state.playingAudio = audio;
  setReactor("speaking", "KONUŞUYOR");
  audio.onended = () => playNextAudio();
  audio.onerror = () => playNextAudio();
  audio.play().catch(() => playNextAudio());
}

function connectWS() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);
  state.ws = ws;

  ws.onopen = () => $("conn-dot").classList.add("online");
  ws.onclose = () => {
    $("conn-dot").classList.remove("online");
    setTimeout(connectWS, 2000);
  };

  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);

    if (msg.type === "thinking") {
      setReactor("thinking", "DÜŞÜNÜYOR");
      const bubble = ensureAssistantBubble();
      if (!state.currentThinkEl) {
        const det = document.createElement("details");
        det.className = "think-box";
        det.innerHTML = `<summary>Düşünme süreci</summary><div class="think-body"></div>`;
        bubble.prepend(det);
        state.currentThinkEl = det.querySelector(".think-body");
      }
      state.currentThinkEl.textContent += msg.text;
      scrollChat();
    } else if (msg.type === "token") {
      if (!state.playingAudio) setReactor("thinking", "YAZIYOR");
      ensureAssistantBubble();
      state.currentRawText += msg.text;
      state.currentTextEl.innerHTML = renderMarkdown(state.currentRawText);
      scrollChat();
    } else if (msg.type === "tool_call") {
      setReactor("thinking", "ARAÇ");
      const bubble = ensureAssistantBubble();
      const pill = document.createElement("span");
      pill.className = "tool-pill";
      pill.textContent = `⚙ ${msg.name}`;
      bubble.querySelector(".tools-wrap").appendChild(pill);
      scrollChat();
    } else if (msg.type === "approval_request") {
      setReactor("thinking", "ONAY BEKLİYOR");
      addApprovalCard(msg.id, msg.name, msg.arguments);
    } else if (msg.type === "audio" || msg.type === "audio_chunk") {
      enqueueAudioB64(msg.audio_b64);
    } else if (msg.type === "done") {
      state.currentMsgEl = null;
      state.currentTextEl = null;
      state.currentRawText = "";
      state.currentThinkEl = null;
      if (!state.playingAudio && !state.audioQueue.length) setReactor("idle", "HAZIR");
      refreshMemory();
    } else if (msg.type === "reminder_due") {
      addMessage("system-note", `⏰ Hatırlatma: ${msg.text}`);
      if ($("opt-speak").checked && msg.audio_b64) enqueueAudioB64(msg.audio_b64);
      refreshMemory();
    } else if (msg.type === "error") {
      addMessage("system-note", `⚠ ${msg.message}`);
      state.currentMsgEl = null;
      setReactor("idle", "HAZIR");
    }
  };
}

function sendPrompt(text) {
  const clean = text.trim();
  if (!clean || !state.ws || state.ws.readyState !== WebSocket.OPEN) return;
  stopSpeech();
  addMessage("user", clean);
  state.currentMsgEl = null;
  setReactor("thinking", "DÜŞÜNÜYOR");
  state.ws.send(
    JSON.stringify({
      type: "chat",
      text: clean,
      thinking: $("opt-thinking").checked,
      speak: $("opt-speak").checked,
      voice: $("opt-voice").value,
    })
  );
}

// ---- Mikrofon & "Hey Mira" Sürekli Dinleme ----
function setupSpeechRecognition() {
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRec) {
    $("mic-hint").textContent = "Tarayıcı ses tanımayı desteklemiyor (Edge veya Chrome kullan).";
    return;
  }

  const rec = new SpeechRec();
  rec.lang = "tr-TR";
  rec.interimResults = false;
  state.recognition = rec;

  rec.onstart = () => {
    state.listening = true;
    setReactor("listening", state.wakeMode ? "HEY MIRA" : "DİNLİYOR");
  };

  rec.onresult = (event) => {
    const transcript = event.results[event.results.length - 1][0].transcript.trim();
    if (!transcript) return;

    if (state.wakeMode) {
      const lower = transcript.toLowerCase();
      const wake = state.assistantName.toLowerCase();
      if (lower.includes(`hey ${wake}`) || lower.startsWith(wake)) {
        const cleaned = transcript.replace(new RegExp(`(hey\\s+)?${wake}[,\\s]*`, "i"), "").trim();
        sendPrompt(cleaned || "Merhaba");
      }
    } else {
      sendPrompt(transcript);
    }
  };

  rec.onend = () => {
    state.listening = false;
    if (state.wakeMode) {
      setTimeout(() => {
        try { rec.start(); } catch {}
      }, 300);
    } else if ($("reactor").dataset.state === "listening") {
      setReactor("idle", "HAZIR");
    }
  };

  rec.onerror = () => {
    state.listening = false;
    setReactor("idle", "HAZIR");
  };
}

function toggleMic() {
  if (!state.recognition) return;
  if (state.listening) {
    state.wakeMode = false;
    $("opt-wake").checked = false;
    state.recognition.stop();
  } else {
    stopSpeech();
    state.recognition.continuous = state.wakeMode;
    try { state.recognition.start(); } catch {}
  }
}

// ---- API Veri Yenileme ----
async function loadConfig() {
  const cfg = await fetch("/api/config").then((r) => r.json());
  state.assistantName = cfg.assistant_name || "Mira";
  $("assistant-title").textContent = state.assistantName.toUpperCase();
  document.title = `${state.assistantName.toUpperCase()} — Kişisel AI Asistan`;
  $("model-badge").textContent = (cfg.model || "").split("/").pop();
  $("security-badge").textContent = `güvenlik: ${cfg.security_mode}`;
  $("opt-thinking").checked = !!cfg.enable_thinking;
  if (cfg.tts_voice) $("opt-voice").value = cfg.tts_voice;
  $("api-banner").classList.toggle("hidden", !!cfg.has_api_key);
}

async function refreshStatus() {
  try {
    const s = await fetch("/api/status").then((r) => r.json());
    $("os-label").textContent = s.os || "";
    $("m-cpu").textContent = `${s.cpu_percent}%`;
    $("b-cpu").style.width = `${s.cpu_percent}%`;
    $("m-ram").textContent = `${s.ram_percent}% (${s.ram_used_gb}/${s.ram_total_gb} GB)`;
    $("b-ram").style.width = `${s.ram_percent}%`;
    $("m-disk").textContent = `${s.disk_percent}% (${s.disk_free_gb} GB boş)`;
    $("b-disk").style.width = `${s.disk_percent}%`;
    if (s.battery_percent !== null && s.battery_percent !== undefined) {
      $("battery-wrap").style.display = "flex";
      $("m-bat").textContent = `${s.battery_percent}%${s.battery_plugged ? " ⚡" : ""}`;
      $("b-bat").style.width = `${s.battery_percent}%`;
    }
  } catch {}
}

function renderRoutines(routines) {
  const grid = $("routines-grid");
  const staticChips = [
    { name: "Ekranıma Bak", prompt: "Ekranıma bak ve ne gördüğünü kısaca özetle." },
    { name: "Panoyu Özetle", prompt: "Panomdaki metni oku ve kısaca özetle." },
    { name: "Müzik Aç", prompt: "YouTube'da rahatlatıcı çalışma müziği aç." },
  ];
  const all = [...(routines || []), ...staticChips];
  grid.innerHTML = "";
  all.forEach((r) => {
    const btn = document.createElement("button");
    btn.className = "chip";
    btn.textContent = r.name;
    btn.title = r.prompt;
    btn.onclick = () => sendPrompt(r.prompt);
    grid.appendChild(btn);
  });
}

async function refreshMemory(loadHistory = false) {
  try {
    const mem = await fetch("/api/memory").then((r) => r.json());
    renderRoutines(mem.routines);

    $("rem-count").textContent = mem.reminders.length;
    $("rem-list").innerHTML = mem.reminders.length
      ? mem.reminders.map((r) => `<li><strong>${escapeHtml(r.text)}</strong><div class="muted">${escapeHtml(r.remind_at.replace("T", " "))}</div></li>`).join("")
      : `<li class="muted">Bekleyen hatırlatıcı yok.</li>`;

    $("note-count").textContent = mem.notes.length;
    $("note-list").innerHTML = mem.notes.length
      ? mem.notes.slice(0, 6).map((n) => `<li><strong>${escapeHtml(n.title)}</strong><div class="muted">${escapeHtml(n.content.slice(0, 70))}</div></li>`).join("")
      : `<li class="muted">Henüz not yok.</li>`;

    if (loadHistory && mem.messages.length) {
      mem.messages.forEach((m) => addMessage(m.role, m.content));
    } else if (loadHistory) {
      addMessage("assistant", `Merhaba, ben ${state.assistantName}. Nasıl yardımcı olabilirim?`);
    }
  } catch {}
}

// ---- Event Listeners ----
$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  const inp = $("input-text");
  sendPrompt(inp.value);
  inp.value = "";
});

$("btn-mic").addEventListener("click", toggleMic);
$("btn-mute").addEventListener("click", stopSpeech);

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") stopSpeech();
});

$("opt-wake").addEventListener("change", (e) => {
  state.wakeMode = e.target.checked;
  if (!state.recognition) return;
  if (state.wakeMode) {
    state.recognition.continuous = true;
    try { state.recognition.start(); } catch {}
  } else {
    state.recognition.continuous = false;
    try { state.recognition.stop(); } catch {}
  }
});

$("btn-clear").addEventListener("click", async () => {
  await fetch("/api/clear", { method: "POST" });
  $("messages").innerHTML = "";
  addMessage("assistant", "Sohbet geçmişi temizlendi.");
});

(async () => {
  await loadConfig();
  setupSpeechRecognition();
  connectWS();
  await refreshStatus();
  await refreshMemory(true);
  setInterval(refreshStatus, 4000);
})();
