import React, { useEffect, useState } from "react";
import { Check, Loader2, Pin, RefreshCw, Trash2 } from "lucide-react";

const post = (url, body, method = "POST") =>
  fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
    .then((r) => r.json())
    .catch(() => ({ ok: false, error: "Sunucuya ulaşılamadı." }));

const TASK_LABELS = { chat: "Sohbet", code: "Kod", vision: "Ekranı görme", summary: "Arka plan özet" };

/** Yapay zekâ sağlayıcıları: Claude, OpenAI, Gemini, NVIDIA, Groq, OpenRouter... */
export function ProvidersSection({ onChange, onTested }) {
  const [data, setData] = useState(null);
  const [edit, setEdit] = useState("");
  const [form, setForm] = useState({ api_key: "", model: "", base_url: "" });
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => fetch("/api/providers").then((r) => r.json()).then(setData).catch(() => setData(null));
  useEffect(() => { load(); }, []);
  if (!data) return null;

  const configured = data.providers.filter((p) => p.configured);
  const save = async (body) => {
    setBusy(true);
    setMsg("");
    const res = await post("/api/providers", body);
    setBusy(false);
    if (!res.ok) return setMsg(res.error || "Kaydedilemedi.");
    setData(res);
    onChange?.();
    return res;
  };

  const saveProvider = async (e) => {
    e.preventDefault();
    const p = data.providers.find((x) => x.id === edit);
    const body = { provider: edit };
    if (form.api_key) body.api_key = form.api_key;
    if (form.model) body.model = form.model;
    if (form.base_url) body.base_url = form.base_url;
    if (!configured.length) body.primary = edit;
    const res = await save(body);
    if (!res) return;
    setForm({ api_key: "", model: "", base_url: "" });
    setBusy(true);
    const t = await post(`/api/providers/${edit}/test`);
    setBusy(false);
    // Teknik ayrıntı (t.error) yerine anlaşılır açıklama; ana ekrandaki uyarı da bunu gösterir
    const problem = t.ok ? "" : t.message || `${p.label} denenemedi: ${t.error}`;
    setMsg(t.ok ? `${p.label} çalışıyor (${t.model}).` : problem);
    onTested?.(problem);
  };

  const current = data.providers.find((p) => p.id === edit);
  return (
    <section>
      <h3>Yapay zekâ</h3>
      <p className="muted">
        Ana sağlayıcı hata verirse anahtarı girilmiş diğerleri sırayla denenir. Anahtarlar yalnızca bu bilgisayardaki <code>.env</code> dosyasına yazılır.
      </p>
      <div className="provider-grid">
        {data.providers.map((p) => (
          <button
            type="button"
            key={p.id}
            className={`provider-chip${p.configured ? " on" : ""}${edit === p.id ? " sel" : ""}`}
            onClick={() => setEdit(edit === p.id ? "" : p.id)}
            title={p.configured ? `Model: ${p.model}` : "Anahtar girilmemiş"}
          >
            {p.label}
            {p.configured && <small>{p.key_hint || "hazır"}{data.primary === p.id ? " · ana" : ""}</small>}
          </button>
        ))}
      </div>
      {current && (
        <form onSubmit={saveProvider} className="keys">
          {current.needs_key && (
            <label>
              {current.label} anahtarı {current.key_url && <a href={current.key_url} target="_blank" rel="noreferrer">al</a>}
              <input type="password" autoComplete="off" placeholder={current.configured ? "Kayıtlı · değiştirmek için yaz" : "Anahtarı yapıştır"} value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} />
            </label>
          )}
          {(current.id === "custom" || current.id === "ollama") && (
            <label>
              Adres
              <input type="text" placeholder={current.base_url || "http://127.0.0.1:11434/v1"} value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
            </label>
          )}
          <label>
            Model
            <input type="text" list={current.suggested_models?.length ? `models-${current.id}` : undefined} placeholder={current.model || current.default_model} value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} />
            {current.suggested_models?.length > 0 && (
              <datalist id={`models-${current.id}`}>
                {current.suggested_models.map((m) => <option key={m} value={m} />)}
              </datalist>
            )}
          </label>
          <div className="voice-row">
            <button type="submit" className="btn btn-accent" disabled={busy}>
              {busy ? <Loader2 size={15} className="spin" /> : <Check size={15} />} Kaydet ve dene
            </button>
            {current.configured && data.primary !== current.id && (
              <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => save({ primary: current.id })}>Ana yap</button>
            )}
          </div>
        </form>
      )}
      {configured.length > 1 && (
        <div className="task-routes">
          {["code", "vision", "summary"].map((task) => (
            <label key={task} className="voice-row">
              <span>{TASK_LABELS[task]}</span>
              <select value={data.tasks[task] === data.primary ? "" : data.tasks[task]} onChange={(e) => save({ [`${task}_provider`]: e.target.value })}>
                <option value="">Ana sağlayıcı</option>
                {configured.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
              </select>
            </label>
          ))}
        </div>
      )}
      {msg && <p className="muted" role="status">{msg}</p>}
    </section>
  );
}

const MODE_LABELS = { both: "İkisi birden (önerilen)", local: "Yalnız bu bilgisayar", cloud: "Yalnız bulut", auto: "Otomatik" };

export function BackupSection() {
  const [st, setSt] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const load = () => fetch("/api/backup").then((r) => r.json()).then(setSt).catch(() => setSt(null));
  useEffect(() => { load(); }, []);
  if (!st) return null;
  const t = st.targets || {};
  const where = [t.local && "bu bilgisayar", t.cloud_folder && "bulut klasörü", t.gdrive && "Google Drive"].filter(Boolean).join(" + ");

  const setMode = async (mode, cloud = t.cloud_kind || "auto") => {
    const res = await post("/api/backup/settings", { mode, cloud });
    if (res.ok) setSt(res);
    else setMsg(res.error);
  };
  const now = async () => {
    setBusy(true);
    const res = await post("/api/backup");
    setBusy(false);
    setMsg(res.ok ? `Yedek alındı: ${(res.places || []).filter((p) => p.ok).map((p) => p.where).join(", ")}` : res.error || (res.places || []).map((p) => p.error).filter(Boolean).join(" "));
    load();
  };
  return (
    <section>
      <h3>Yedek</h3>
      <div className="voice-row">
        <select value={st.targets?.mode || "auto"} onChange={(e) => setMode(e.target.value)} aria-label="Yedek yeri">
          {Object.entries(MODE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <button type="button" className="btn btn-quiet" onClick={now} disabled={busy}>
          {busy ? <Loader2 size={15} className="spin" /> : null} Şimdi yedekle
        </button>
      </div>
      <p className="muted">
        Günde bir kez: {where || "—"}.{t.cloud_missing ? " Bulut bulunamadı: OneDrive/Google Drive/Dropbox kur ya da Google'a bağlan." : ""}
        {st.last_run?.at ? ` Son yedek: ${st.last_run.at.replace("T", " ")}` : ""}
      </p>
      {msg && <p className="muted" role="status">{msg}</p>}
    </section>
  );
}

const SOURCE_LABELS = { calendar: "Takvim yaklaşınca", mail: "Önemli mail", system: "Pil / disk uyarısı", morning: "Sabah selamı" };

export function ProactiveSection({ name }) {
  const [st, setSt] = useState(null);
  useEffect(() => { fetch("/api/proactive").then((r) => r.json()).then(setSt).catch(() => setSt(null)); }, []);
  if (!st) return null;
  const save = async (body) => {
    const res = await post("/api/proactive", body);
    if (res.ok) setSt(res);
  };
  const toggleSource = (s, on) => save({ sources: on ? [...st.sources, s] : st.sources.filter((x) => x !== s) });
  return (
    <section>
      <h3>Kendiliğinden haber ver</h3>
      <label className="toggle">
        <span><b>{name} sorulmadan haber versin</b><small>Önemli bir şey olunca konuşur; sessiz saatlerde yalnızca yazar</small></span>
        <input type="checkbox" checked={st.enabled} onChange={(e) => save({ enabled: e.target.checked })} />
        <i aria-hidden="true" />
      </label>
      {st.enabled && (
        <>
          <div className="provider-grid">
            {st.all_sources.map((s) => (
              <button type="button" key={s} className={`provider-chip${st.sources.includes(s) ? " on" : ""}`} onClick={() => toggleSource(s, !st.sources.includes(s))}>
                {SOURCE_LABELS[s] || s}
              </button>
            ))}
          </div>
          <div className="voice-row">
            <label>Sessiz saatler <input type="text" defaultValue={st.quiet} size={6} onBlur={(e) => save({ quiet: e.target.value })} /></label>
            <label>Takvimden kaç dk önce <input type="number" min={1} max={120} defaultValue={st.lead_minutes} onBlur={(e) => save({ lead_minutes: Number(e.target.value) })} /></label>
          </div>
        </>
      )}
    </section>
  );
}

const CAT_LABELS = { kişisel: "Kişisel", tercih: "Tercih", ilişki: "Yakınlar", iş: "İş", sağlık: "Sağlık", hedef: "Hedef", alışkanlık: "Alışkanlık", diğer: "Diğer" };

export function MemoriesSection() {
  const [items, setItems] = useState(null);
  const load = () => fetch("/api/memories").then((r) => r.json()).then((d) => setItems(d.memories || [])).catch(() => setItems([]));
  useEffect(() => { load(); }, []);
  if (items === null) return null;
  const remove = async (id) => { await post(`/api/memories/${id}`, undefined, "DELETE"); load(); };
  const pin = async (id, pinned) => { await post(`/api/memories/${id}/pin?pinned=${pinned}`); load(); };
  return (
    <section>
      <h3>Hafıza</h3>
      <p className="muted">
        Konuşmalarından kalıcı bilgileri kendisi öğrenir ("şunu hatırla" da diyebilirsin). Sabitlenenler her konuşmada hatırlanır. Yanlışı silebilirsin.
      </p>
      {items.length === 0 && <p className="muted">Henüz bir şey öğrenmedi.</p>}
      <ul className="memory-list">
        {items.slice(0, 60).map((m) => (
          <li key={m.id}>
            <span className="memory-cat">{CAT_LABELS[m.category] || m.category}</span>
            <span className="memory-text">{m.text}</span>
            <button type="button" className={`icon-btn${m.pinned ? " on" : ""}`} onClick={() => pin(m.id, !m.pinned)} aria-label="Sabitle" title="Sabitle"><Pin size={14} /></button>
            <button type="button" className="icon-btn" onClick={() => remove(m.id)} aria-label="Sil" title="Sil"><Trash2 size={14} /></button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Eklentiler: eklentiler/ klasöründeki Python dosyalarıyla eklenen araçlar */
export function PluginsSection() {
  const [st, setSt] = useState(null);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const load = () => fetch("/api/eklentiler").then((r) => r.json()).then((d) => setSt(d && Array.isArray(d.plugins) ? d : null)).catch(() => setSt(null));
  useEffect(() => { load(); }, []);
  if (!st) return null;

  const act = async (key, url) => {
    setBusy(key);
    setMsg("");
    const res = await post(url);
    setBusy("");
    if (res.plugins) setSt(res);
    if (res.ok === false) setMsg(res.error || "İşlem yapılamadı.");
  };

  return (
    <section>
      <h3>Eklentiler</h3>
      <p className="muted">
        <code>eklentiler</code> klasörüne bıraktığın Python dosyaları Mira'ya yeni araç ekler (ör. "mc aç" deyince oyunu başlatmak). Nasıl yazılacağı:{" "}
        <code>eklentiler/README.md</code>. Eklentiler bilgisayarında senin yetkinle çalışır: yalnızca güvendiklerini koy.
      </p>
      {st.plugins.length === 0 && <p className="muted">Henüz eklenti yok.</p>}
      {st.plugins.length > 0 && (
        <ul className="memory-list">
          {st.plugins.map((p) => (
            <li key={p.name} style={{ flexWrap: "wrap" }}>
              <span className="memory-cat">{p.status === "ok" ? "yüklü" : "hata"}</span>
              <span className="memory-text">
                <b>{p.name}</b>{" "}
                <small className="muted">{p.tools.map((t) => `${t.name}${t.active === false ? " (kapalı)" : t.onay ? "" : " (onaysız)"}`).join(", ")}</small>
                {p.error && <small className="muted" role="alert"><br />{p.error}</small>}
              </span>
            </li>
          ))}
        </ul>
      )}
      <div className="voice-row">
        <button type="button" className="btn btn-quiet" disabled={!!busy} onClick={() => act("reload", "/api/eklentiler/reload")}>
          {busy === "reload" ? <Loader2 size={15} className="spin" /> : <RefreshCw size={15} />} Yeniden yükle
        </button>
        <button type="button" className="btn btn-quiet" disabled={!!busy} onClick={() => act("open", "/api/eklentiler/open")}>
          Klasörü aç
        </button>
        <small className="muted">{st.active_tools} araç</small>
      </div>
      {st.notice && <p className="muted" role="alert">{st.notice}</p>}
      {msg && <p className="muted" role="alert">{msg}</p>}
    </section>
  );
}

const MCP_STATUS = { ready: "bağlı", starting: "açılıyor", error: "hata", disabled: "kapalı", off: "durdu" };

/** MCP bağlantıları: başkalarının yazdığı araç sunucuları (data/mcp.json) */
export function McpSection() {
  const [st, setSt] = useState(null);
  const [busy, setBusy] = useState("");
  const [open, setOpen] = useState("");
  // Eski bir sunucu /api/mcp'yi bilmez (404): bölüm o zaman hiç görünmez
  const load = () => fetch("/api/mcp").then((r) => r.json()).then((d) => setSt(d && Array.isArray(d.servers) ? d : null)).catch(() => setSt(null));
  useEffect(() => { load(); }, []);
  if (!st) return null;

  const act = async (key, url) => {
    setBusy(key);
    const res = await post(url);
    setBusy("");
    if (res.servers) setSt(res);
    else setSt({ ...st, errors: [res.error || "İşlem yapılamadı."] });
  };

  return (
    <section>
      <h3>Bağlantılar (MCP)</h3>
      <p className="muted">
        Hazır MCP sunucularıyla Mira'ya yeni yetenekler eklenir (GitHub, Notion, akıllı ev…). Sunucular <code>{st.config_path || "data/mcp.json"}</code> dosyasına yazılır.
        Bir MCP sunucusu bilgisayarında program çalıştırır: yalnızca güvendiklerini ekle. Araçları onay ister.
      </p>
      {!st.config_exists && <p className="muted">Henüz sunucu yok. Örnek için <code>mcp.example.json</code> ve <code>MCP.md</code> dosyalarına bak.</p>}
      {st.servers.length > 0 && (
        <ul className="memory-list">
          {st.servers.map((s) => (
            <li key={s.name} style={{ flexWrap: "wrap" }}>
              <span className="memory-cat">{MCP_STATUS[s.status] || s.status}</span>
              <span className="memory-text">
                <button type="button" className="btn-link" onClick={() => setOpen(open === s.name ? "" : s.name)} title={s.target}>
                  <b>{s.name}</b>
                </button>{" "}
                <small className="muted">
                  {s.status === "ready" ? `${s.tools.length} araç` : ""}
                  {s.hidden_tools ? ` · ${s.hidden_tools} tanesi sınır yüzünden kapalı` : ""}
                  {s.trust === "read_only" ? " · okuma araçları onaysız" : ""}
                </small>
                {s.error && <small className="muted" role="alert"><br />{s.error}</small>}
                {(s.unknown_auto_approve || []).length > 0 && (
                  <small className="muted" role="alert"><br />autoApprove'da bu sunucuda olmayan araç: {s.unknown_auto_approve.join(", ")}</small>
                )}
              </span>
              <label className="toggle" title={s.status === "disabled" ? "Aç" : "Kapat"}>
                <input
                  type="checkbox"
                  checked={s.status !== "disabled"}
                  disabled={!!busy}
                  onChange={(e) => act(s.name, `/api/mcp/${encodeURIComponent(s.name)}/${e.target.checked ? "enable" : "disable"}`)}
                  aria-label={`${s.name} sunucusunu aç/kapat`}
                />
                <i aria-hidden="true" />
              </label>
              {open === s.name && s.tools.length > 0 && (
                <small className="muted" style={{ flexBasis: "100%" }}>
                  {s.tools.map((t) => `${t.name}${t.risk === "safe" ? " (onaysız)" : t.risk === "hidden" ? " (kapalı)" : ""}`).join(", ")}
                </small>
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="voice-row">
        <button type="button" className="btn btn-quiet" disabled={!!busy} onClick={() => act("reload", "/api/mcp/reload")}>
          {busy === "reload" ? <Loader2 size={15} className="spin" /> : <RefreshCw size={15} />} Yeniden yükle
        </button>
        <small className="muted">{st.active_tools} / {st.max_tools} araç etkin</small>
      </div>
      {(st.errors || []).map((e) => <p key={e} className="muted" role="alert">{e}</p>)}
    </section>
  );
}
