import React, { useCallback, useEffect, useState } from "react";
import { Archive, Loader2, RefreshCw, X } from "lucide-react";
import { toolLabel } from "../labels.js";
import { getLocale, t, useLang } from "../i18n.js";

// label: çeviri anahtarı
const RANGES = [
  { days: 1, label: "stats.today" },
  { days: 7, label: "stats.days7" },
  { days: 30, label: "stats.days30" },
];

const fmtMs = (ms) => (ms == null ? "—" : ms >= 1000 ? t("stats.seconds", { n: (ms / 1000).toFixed(1) }) : t("stats.ms", { n: ms }));
const fmtWhen = (iso) => {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString(getLocale(), { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
  } catch {
    return iso;
  }
};
const fmtUptime = (s) => {
  if (s == null) return "—";
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h ? t("stats.uptimeHours", { h, m }) : t("stats.uptimeMinutes", { m });
};

function Tile({ label, value, sub, tone }) {
  return (
    <div className={`stat-tile ${tone || ""}`}>
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
      {sub && <span className="stat-sub">{sub}</span>}
    </div>
  );
}

function DayBars({ days }) {
  if (!days.length) return <p className="muted">{t("stats.noCalls")}</p>;
  const max = Math.max(...days.map((d) => d.calls), 1);
  return (
    <div className="day-bars" role="img" aria-label={t("stats.perDayAria")}>
      {days.map((d) => (
        <div key={d.day} className="day-bar" title={t("stats.dayTitle", { day: d.day, calls: d.calls, errors: d.errors || 0 })}>
          <div className="day-bar-track">
            <i style={{ height: `${(d.calls / max) * 100}%` }} />
            {d.errors > 0 && <b style={{ height: `${(d.errors / max) * 100}%` }} />}
          </div>
          <span>{d.day.slice(8, 10)}</span>
        </div>
      ))}
    </div>
  );
}

export default function StatsDrawer({ open, onClose }) {
  useLang();
  const [days, setDays] = useState(7);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [backingUp, setBackingUp] = useState(false);
  const [backupMsg, setBackupMsg] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await fetch(`/api/stats?days=${days}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setData(await res.json());
    } catch (e) {
      setError(t("stats.loadFailed", { error: e.message }));
    } finally {
      setLoading(false);
    }
  }, [days]);

  useEffect(() => {
    if (open) load();
  }, [open, load]);

  const backupNow = async () => {
    setBackingUp(true);
    setBackupMsg("");
    try {
      const res = await fetch("/api/backup", { method: "POST" });
      const out = await res.json();
      setBackupMsg(out.ok ? t("stats.backupDone", { kb: out.size_kb }) : out.error || t("stats.backupFailed"));
      load();
    } catch (e) {
      setBackupMsg(t("stats.backupFailedDetail", { error: e.message }));
    } finally {
      setBackingUp(false);
    }
  };

  if (!open) return null;

  const tot = data?.totals || {};
  const errRate = tot.tool_calls ? Math.round(((tot.tool_errors || 0) / tot.tool_calls) * 100) : 0;
  const model = data?.models?.[0];
  const b = data?.backup;
  const srv = data?.server || {};

  return (
    <div className="scrim" onMouseDown={onClose}>
      <aside className="drawer stats-drawer" role="dialog" aria-label={t("top.stats")} onMouseDown={(e) => e.stopPropagation()}>
        <header className="drawer-head">
          <h2>{t("stats.title")}</h2>
          <div className="top-actions">
            <button type="button" className="icon-btn" onClick={load} aria-label={t("stats.refresh")} title={t("stats.refresh")}>
              {loading ? <Loader2 size={17} className="spin" /> : <RefreshCw size={17} />}
            </button>
            <button type="button" className="icon-btn" onClick={onClose} aria-label={t("common.close")}><X size={18} /></button>
          </div>
        </header>

        <div className="range-tabs" role="tablist" aria-label={t("stats.range")}>
          {RANGES.map((r) => (
            <button key={r.days} type="button" role="tab" aria-selected={days === r.days} className={days === r.days ? "on" : ""} onClick={() => setDays(r.days)}>
              {t(r.label)}
            </button>
          ))}
        </div>

        {error && <p className="muted" role="alert">{error}</p>}

        {data && (
          <>
            <section>
              <div className="stat-grid">
                <Tile label={t("stats.toolCalls")} value={tot.tool_calls ?? 0} sub={t("stats.messages", { n: tot.messages ?? 0 })} />
                <Tile label={t("stats.errorRate")} value={t("stats.errorRateValue", { n: errRate })} sub={t("stats.errors", { n: tot.tool_errors || 0 })} tone={errRate >= 20 ? "bad" : errRate >= 8 ? "warn" : "ok"} />
                <Tile label={t("stats.firstReply")} value={fmtMs(model?.first_token_p50)} sub={model ? t("stats.slowest", { value: fmtMs(model.first_token_p95) }) : t("stats.noMeasurement")} />
                <Tile label={t("stats.modelErrors")} value={model?.errors ?? 0} sub={t("stats.modelCalls", { n: tot.model_calls ?? 0 })} tone={model?.errors ? "warn" : ""} />
              </div>
            </section>

            <section>
              <h3>{t("stats.perDay")}</h3>
              <DayBars days={data.per_day || []} />
            </section>

            <section>
              <h3>{t("stats.topTools")}</h3>
              {(data.tools || []).length === 0 ? (
                <p className="muted">{t("stats.noTools")}</p>
              ) : (
                <table className="stat-table">
                  <thead>
                    <tr><th>{t("stats.colTool")}</th><th>{t("stats.colCalls")}</th><th>{t("stats.colErrors")}</th><th>{t("stats.colAvg")}</th></tr>
                  </thead>
                  <tbody>
                    {data.tools.slice(0, 12).map((row) => (
                      <tr key={row.name}>
                        <td title={row.name}>{toolLabel(row.name)}</td>
                        <td>{row.calls}</td>
                        <td className={row.errors ? "bad" : ""}>{row.errors || 0}</td>
                        <td>{fmtMs(row.avg_ms)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>

            {(data.recent_errors || []).length > 0 && (
              <section>
                <h3>{t("stats.recentErrors")}</h3>
                <ul className="err-list">
                  {data.recent_errors.map((e, i) => (
                    <li key={`${e.at}-${i}`}>
                      <b>{toolLabel(e.name)}</b>
                      <span className="muted">{fmtWhen(e.at)}</span>
                      {e.error && <p>{e.error}</p>}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <section>
              <h3>{t("backup.title")}</h3>
              {b?.enabled === false ? (
                <p className="muted">{t("stats.backupOff")}</p>
              ) : (
                <p>{b?.last ? t("stats.backupLast", { at: fmtWhen(b.last.at), count: b.count, keep: b.keep }) : t("stats.backupNone")}</p>
              )}
              <p className="muted mono">{b?.folder}</p>
              {!b?.include_secrets && <p className="muted">{t("stats.noSecrets")}</p>}
              <button type="button" className="btn sm" onClick={backupNow} disabled={backingUp}>
                {backingUp ? <Loader2 size={14} className="spin" /> : <Archive size={14} />} {t("backup.now")}
              </button>
              {backupMsg && <p className="muted" aria-live="polite">{backupMsg}</p>}
            </section>

            <section>
              <h3>{t("stats.server")}</h3>
              <dl className="about">
                <dt>{t("stats.uptime")}</dt><dd>{fmtUptime(srv.uptime_s)}</dd>
                <dt>{t("stats.clients")}</dt><dd>{srv.clients ?? "—"}</dd>
                <dt>{t("settings.model")}</dt><dd>{srv.model}</dd>
                <dt>{t("settings.security")}</dt><dd>{srv.security_mode}</dd>
                <dt>Google</dt><dd>{srv.google ? t("common.connected") : t("common.notConnected")}</dd>
                <dt>{t("stats.summaries")}</dt><dd>{tot.summaries ?? 0}</dd>
              </dl>
            </section>
          </>
        )}
      </aside>
    </div>
  );
}
