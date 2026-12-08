import React, { useEffect, useState } from "react";
import { Check, Loader2, Pin, RefreshCw, Trash2 } from "lucide-react";
import { t, useLang } from "../i18n.js";

// Sağlayıcı adlarının açıklama kısmı (ücretsiz, çok hızlı…) sunucudan Türkçe gelir; arayüz dilinde gösterilir
const providerLabel = (p) => {
  const key = `provider.${p.id}`;
  const text = t(key);
  return text === key ? p.label : text;
};

const post = (url, body, method = "POST") =>
  fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
    .then((r) => r.json())
    .catch(() => ({ ok: false, error: t("common.serverUnreachable") }));

// Değerler çeviri anahtarı
const TASK_LABELS = { chat: "ai.taskChat", code: "ai.taskCode", vision: "ai.taskVision", summary: "ai.taskSummary" };

/** Yapay zekâ sağlayıcıları: Claude, OpenAI, Gemini, NVIDIA, Groq, OpenRouter... */
export function ProvidersSection({ onChange, onTested }) {
  useLang();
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
    if (!res.ok) return setMsg(res.error || t("common.saveFailed"));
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
    const probe = await post(`/api/providers/${edit}/test`);
    setBusy(false);
    // Teknik ayrıntı (probe.error) yerine anlaşılır açıklama; ana ekrandaki uyarı da bunu gösterir
    const problem = probe.ok ? "" : probe.message || t("ai.testFailed", { label: providerLabel(p), error: probe.error });
    setMsg(probe.ok ? t("ai.works", { label: providerLabel(p), model: probe.model }) : problem);
    onTested?.(problem);
  };

  const current = data.providers.find((p) => p.id === edit);
  return (
    <section>
      <h3>{t("ai.title")}</h3>
      <p className="muted">
        {t("ai.introBefore")}<code>.env</code>{t("ai.introAfter")}
      </p>
      <div className="provider-grid">
        {data.providers.map((p) => (
          <button
            type="button"
            key={p.id}
            className={`provider-chip${p.configured ? " on" : ""}${edit === p.id ? " sel" : ""}`}
            onClick={() => setEdit(edit === p.id ? "" : p.id)}
            title={p.configured ? t("ai.modelTitle", { model: p.model }) : t("ai.noKey")}
          >
            {providerLabel(p)}
            {p.configured && <small>{p.key_hint || t("ai.ready")}{data.primary === p.id ? t("ai.primarySuffix") : ""}</small>}
          </button>
        ))}
      </div>
      {current && (
        <form onSubmit={saveProvider} className="keys">
          {current.needs_key && (
            <label>
              {t("ai.keyLabel", { label: providerLabel(current) })} {current.key_url && <a href={current.key_url} target="_blank" rel="noreferrer">{t("common.getKey")}</a>}
              <input type="password" autoComplete="off" placeholder={current.configured ? t("common.savedPlaceholder") : t("ai.pasteKey")} value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} />
            </label>
          )}
          {(current.id === "custom" || current.id === "ollama") && (
            <label>
              {t("ai.address")}
              <input type="text" placeholder={current.base_url || "http://127.0.0.1:11434/v1"} value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
            </label>
          )}
          <label>
            {t("settings.model")}
            <input type="text" list={current.suggested_models?.length ? `models-${current.id}` : undefined} placeholder={current.model || current.default_model} value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} />
            {current.suggested_models?.length > 0 && (
              <datalist id={`models-${current.id}`}>
                {current.suggested_models.map((m) => <option key={m} value={m} />)}
              </datalist>
            )}
          </label>
          <div className="voice-row">
            <button type="submit" className="btn btn-accent" disabled={busy}>
              {busy ? <Loader2 size={15} className="spin" /> : <Check size={15} />} {t("ai.saveAndTest")}
            </button>
            {current.configured && data.primary !== current.id && (
              <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => save({ primary: current.id })}>{t("ai.makePrimary")}</button>
            )}
          </div>
        </form>
      )}
      {configured.length > 1 && (
        <div className="task-routes">
          {["code", "vision", "summary"].map((task) => (
            <label key={task} className="voice-row">
              <span>{t(TASK_LABELS[task])}</span>
              <select value={data.tasks[task] === data.primary ? "" : data.tasks[task]} onChange={(e) => save({ [`${task}_provider`]: e.target.value })}>
                <option value="">{t("ai.primaryProvider")}</option>
                {configured.map((p) => <option key={p.id} value={p.id}>{providerLabel(p)}</option>)}
              </select>
            </label>
          ))}
        </div>
      )}
      {msg && <p className="muted" role="status">{msg}</p>}
    </section>
  );
}

const MODE_LABELS = { both: "backup.modeBoth", local: "backup.modeLocal", cloud: "backup.modeCloud", auto: "backup.modeAuto" };

export function BackupSection() {
  useLang();
  const [st, setSt] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const load = () => fetch("/api/backup").then((r) => r.json()).then(setSt).catch(() => setSt(null));
  useEffect(() => { load(); }, []);
  if (!st) return null;
  const tg = st.targets || {};
  const where = [tg.local && t("backup.thisComputer"), tg.cloud_folder && t("backup.cloudFolder"), tg.gdrive && "Google Drive"].filter(Boolean).join(" + ");

  const setMode = async (mode, cloud = tg.cloud_kind || "auto") => {
    const res = await post("/api/backup/settings", { mode, cloud });
    if (res.ok) setSt(res);
    else setMsg(res.error);
  };
  const now = async () => {
    setBusy(true);
    const res = await post("/api/backup");
    setBusy(false);
    setMsg(res.ok ? t("backup.doneAt", { where: (res.places || []).filter((p) => p.ok).map((p) => p.where).join(", ") }) : res.error || (res.places || []).map((p) => p.error).filter(Boolean).join(" "));
    load();
  };
  return (
    <section>
      <h3>{t("backup.title")}</h3>
      <div className="voice-row">
        <select value={st.targets?.mode || "auto"} onChange={(e) => setMode(e.target.value)} aria-label={t("backup.place")}>
          {Object.entries(MODE_LABELS).map(([k, v]) => <option key={k} value={k}>{t(v)}</option>)}
        </select>
        <button type="button" className="btn btn-quiet" onClick={now} disabled={busy}>
          {busy ? <Loader2 size={15} className="spin" /> : null} {t("backup.now")}
        </button>
      </div>
      <p className="muted">
        {t("backup.daily", { where: where || "—" })}{tg.cloud_missing ? t("backup.noCloud") : ""}
        {st.last_run?.at ? t("backup.last", { at: st.last_run.at.replace("T", " ") }) : ""}
      </p>
      {msg && <p className="muted" role="status">{msg}</p>}
    </section>
  );
}

const SOURCE_LABELS = { calendar: "proactive.sourceCalendar", mail: "proactive.sourceMail", system: "proactive.sourceSystem", morning: "proactive.sourceMorning" };

export function ProactiveSection({ name }) {
  useLang();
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
      <h3>{t("proactive.title")}</h3>
      <label className="toggle">
        <span><b>{t("proactive.enable", { name })}</b><small>{t("proactive.enableHint")}</small></span>
        <input type="checkbox" checked={st.enabled} onChange={(e) => save({ enabled: e.target.checked })} />
        <i aria-hidden="true" />
      </label>
      {st.enabled && (
        <>
          <div className="provider-grid">
            {st.all_sources.map((s) => (
              <button type="button" key={s} className={`provider-chip${st.sources.includes(s) ? " on" : ""}`} onClick={() => toggleSource(s, !st.sources.includes(s))}>
                {SOURCE_LABELS[s] ? t(SOURCE_LABELS[s]) : s}
              </button>
            ))}
          </div>
          <div className="voice-row">
            <label>{t("proactive.quietHours")} <input type="text" defaultValue={st.quiet} size={6} onBlur={(e) => save({ quiet: e.target.value })} /></label>
            <label>{t("proactive.leadMinutes")} <input type="number" min={1} max={120} defaultValue={st.lead_minutes} onBlur={(e) => save({ lead_minutes: Number(e.target.value) })} /></label>
          </div>
        </>
      )}
    </section>
  );
}

const CAT_LABELS = { kişisel: "memory.catPersonal", tercih: "memory.catPreference", ilişki: "memory.catPeople", iş: "memory.catWork", sağlık: "memory.catHealth", hedef: "memory.catGoal", alışkanlık: "memory.catHabit", diğer: "memory.catOther" };

export function MemoriesSection() {
  useLang();
  const [items, setItems] = useState(null);
  const load = () => fetch("/api/memories").then((r) => r.json()).then((d) => setItems(d.memories || [])).catch(() => setItems([]));
  useEffect(() => { load(); }, []);
  if (items === null) return null;
  const remove = async (id) => { await post(`/api/memories/${id}`, undefined, "DELETE"); load(); };
  const pin = async (id, pinned) => { await post(`/api/memories/${id}/pin?pinned=${pinned}`); load(); };
  return (
    <section>
      <h3>{t("memory.title")}</h3>
      <p className="muted">
        {t("memory.intro")}
      </p>
      {items.length === 0 && <p className="muted">{t("memory.empty")}</p>}
      <ul className="memory-list">
        {items.slice(0, 60).map((m) => (
          <li key={m.id}>
            <span className="memory-cat">{CAT_LABELS[m.category] ? t(CAT_LABELS[m.category]) : m.category}</span>
            <span className="memory-text">{m.text}</span>
            <button type="button" className={`icon-btn${m.pinned ? " on" : ""}`} onClick={() => pin(m.id, !m.pinned)} aria-label={t("memory.pin")} title={t("memory.pin")}><Pin size={14} /></button>
            <button type="button" className="icon-btn" onClick={() => remove(m.id)} aria-label={t("common.delete")} title={t("common.delete")}><Trash2 size={14} /></button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Eklentiler: eklentiler/ klasöründeki Python dosyalarıyla eklenen araçlar */
export function PluginsSection() {
  useLang();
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
    if (res.ok === false) setMsg(res.error || t("common.actionFailed"));
  };

  return (
    <section>
      <h3>{t("plugins.title")}</h3>
      <p className="muted">
        {t("plugins.intro0")}<code>eklentiler</code>{t("plugins.intro1")}{" "}
        <code>eklentiler/README.md</code>{t("plugins.intro2")}
      </p>
      {st.plugins.length === 0 && <p className="muted">{t("plugins.empty")}</p>}
      {st.plugins.length > 0 && (
        <ul className="memory-list">
          {st.plugins.map((p) => (
            <li key={p.name} style={{ flexWrap: "wrap" }}>
              <span className="memory-cat">{p.status === "ok" ? t("plugins.loaded") : t("common.error")}</span>
              <span className="memory-text">
                <b>{p.name}</b>{" "}
                <small className="muted">{p.tools.map((tool) => `${tool.name}${tool.active === false ? t("common.off") : tool.onay ? "" : t("common.noApproval")}`).join(", ")}</small>
                {p.error && <small className="muted" role="alert"><br />{p.error}</small>}
              </span>
            </li>
          ))}
        </ul>
      )}
      <div className="voice-row">
        <button type="button" className="btn btn-quiet" disabled={!!busy} onClick={() => act("reload", "/api/eklentiler/reload")}>
          {busy === "reload" ? <Loader2 size={15} className="spin" /> : <RefreshCw size={15} />} {t("common.reload")}
        </button>
        <button type="button" className="btn btn-quiet" disabled={!!busy} onClick={() => act("open", "/api/eklentiler/open")}>
          {t("plugins.openFolder")}
        </button>
        <small className="muted">{t("common.toolCount", { n: st.active_tools })}</small>
      </div>
      {st.notice && <p className="muted" role="alert">{st.notice}</p>}
      {msg && <p className="muted" role="alert">{msg}</p>}
    </section>
  );
}

const MCP_STATUS = { ready: "mcp.statusReady", starting: "mcp.statusStarting", error: "common.error", disabled: "mcp.statusDisabled", off: "mcp.statusOff" };

/** MCP bağlantıları: başkalarının yazdığı araç sunucuları (data/mcp.json) */
export function McpSection() {
  useLang();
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
    else setSt({ ...st, errors: [res.error || t("common.actionFailed")] });
  };

  return (
    <section>
      <h3>{t("mcp.title")}</h3>
      <p className="muted">
        {t("mcp.intro1")}<code>{st.config_path || "data/mcp.json"}</code>{t("mcp.intro2")}
      </p>
      {!st.config_exists && <p className="muted">{t("mcp.empty1")}<code>mcp.example.json</code>{t("mcp.empty2")}<code>MCP.md</code>{t("mcp.empty3")}</p>}
      {st.servers.length > 0 && (
        <ul className="memory-list">
          {st.servers.map((s) => (
            <li key={s.name} style={{ flexWrap: "wrap" }}>
              <span className="memory-cat">{MCP_STATUS[s.status] ? t(MCP_STATUS[s.status]) : s.status}</span>
              <span className="memory-text">
                <button type="button" className="btn-link" onClick={() => setOpen(open === s.name ? "" : s.name)} title={s.target}>
                  <b>{s.name}</b>
                </button>{" "}
                <small className="muted">
                  {s.status === "ready" ? t("common.toolCount", { n: s.tools.length }) : ""}
                  {s.hidden_tools ? t("mcp.hiddenTools", { n: s.hidden_tools }) : ""}
                  {s.trust === "read_only" ? t("mcp.readOnly") : ""}
                </small>
                {s.error && <small className="muted" role="alert"><br />{s.error}</small>}
                {(s.unknown_auto_approve || []).length > 0 && (
                  <small className="muted" role="alert"><br />{t("mcp.unknownAutoApprove", { list: s.unknown_auto_approve.join(", ") })}</small>
                )}
              </span>
              <label className="toggle" title={s.status === "disabled" ? t("mcp.turnOn") : t("mcp.turnOff")}>
                <input
                  type="checkbox"
                  checked={s.status !== "disabled"}
                  disabled={!!busy}
                  onChange={(e) => act(s.name, `/api/mcp/${encodeURIComponent(s.name)}/${e.target.checked ? "enable" : "disable"}`)}
                  aria-label={t("mcp.toggle", { name: s.name })}
                />
                <i aria-hidden="true" />
              </label>
              {open === s.name && s.tools.length > 0 && (
                <small className="muted" style={{ flexBasis: "100%" }}>
                  {s.tools.map((tool) => `${tool.name}${tool.risk === "safe" ? t("common.noApproval") : tool.risk === "hidden" ? t("common.off") : ""}`).join(", ")}
                </small>
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="voice-row">
        <button type="button" className="btn btn-quiet" disabled={!!busy} onClick={() => act("reload", "/api/mcp/reload")}>
          {busy === "reload" ? <Loader2 size={15} className="spin" /> : <RefreshCw size={15} />} {t("common.reload")}
        </button>
        <small className="muted">{t("mcp.activeTools", { active: st.active_tools, max: st.max_tools })}</small>
      </div>
      {(st.errors || []).map((e) => <p key={e} className="muted" role="alert">{e}</p>)}
    </section>
  );
}
