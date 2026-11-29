import React, { useCallback, useEffect, useState } from "react";
import { Archive, Loader2, RefreshCw, X } from "lucide-react";
import { toolLabel } from "../labels.js";

const RANGES = [
  { days: 1, label: "Bugün" },
  { days: 7, label: "7 gün" },
  { days: 30, label: "30 gün" },
];

const fmtMs = (ms) => (ms == null ? "—" : ms >= 1000 ? `${(ms / 1000).toFixed(1)} sn` : `${ms} ms`);
const fmtWhen = (iso) => {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("tr-TR", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
  } catch {
    return iso;
  }
};
const fmtUptime = (s) => {
  if (s == null) return "—";
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h ? `${h} sa ${m} dk` : `${m} dk`;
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
  if (!days.length) return <p className="muted">Bu aralıkta araç çağrısı yok.</p>;
  const max = Math.max(...days.map((d) => d.calls), 1);
  return (
    <div className="day-bars" role="img" aria-label="Günlere göre araç çağrısı">
      {days.map((d) => (
        <div key={d.day} className="day-bar" title={`${d.day}: ${d.calls} çağrı, ${d.errors || 0} hata`}>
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
      setError(`Durum bilgisi alınamadı (${e.message}).`);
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
      setBackupMsg(out.ok ? `Yedek alındı (${out.size_kb} KB).` : out.error || "Yedek alınamadı.");
      load();
    } catch (e) {
      setBackupMsg(`Yedek alınamadı (${e.message}).`);
    } finally {
      setBackingUp(false);
    }
  };

  if (!open) return null;

  const t = data?.totals || {};
  const errRate = t.tool_calls ? Math.round(((t.tool_errors || 0) / t.tool_calls) * 100) : 0;
  const model = data?.models?.[0];
  const b = data?.backup;
  const srv = data?.server || {};

  return (
    <div className="scrim" onMouseDown={onClose}>
      <aside className="drawer stats-drawer" role="dialog" aria-label="Durum ve kullanım" onMouseDown={(e) => e.stopPropagation()}>
        <header className="drawer-head">
          <h2>Durum</h2>
          <div className="top-actions">
            <button type="button" className="icon-btn" onClick={load} aria-label="Yenile" title="Yenile">
              {loading ? <Loader2 size={17} className="spin" /> : <RefreshCw size={17} />}
            </button>
            <button type="button" className="icon-btn" onClick={onClose} aria-label="Kapat"><X size={18} /></button>
          </div>
        </header>

        <div className="range-tabs" role="tablist" aria-label="Zaman aralığı">
          {RANGES.map((r) => (
            <button key={r.days} type="button" role="tab" aria-selected={days === r.days} className={days === r.days ? "on" : ""} onClick={() => setDays(r.days)}>
              {r.label}
            </button>
          ))}
        </div>

        {error && <p className="muted" role="alert">{error}</p>}

        {data && (
          <>
            <section>
              <div className="stat-grid">
                <Tile label="Araç çağrısı" value={t.tool_calls ?? 0} sub={`${t.messages ?? 0} mesaj`} />
                <Tile label="Hata oranı" value={`%${errRate}`} sub={`${t.tool_errors || 0} hata`} tone={errRate >= 20 ? "bad" : errRate >= 8 ? "warn" : "ok"} />
                <Tile label="İlk cevap" value={fmtMs(model?.first_token_p50)} sub={model ? `yavaş olanlar ${fmtMs(model.first_token_p95)}` : "henüz ölçüm yok"} />
                <Tile label="Model hatası" value={model?.errors ?? 0} sub={`${t.model_calls ?? 0} model çağrısı`} tone={model?.errors ? "warn" : ""} />
              </div>
            </section>

            <section>
              <h3>Günlere göre</h3>
              <DayBars days={data.per_day || []} />
            </section>

            <section>
              <h3>En çok kullanılan araçlar</h3>
              {(data.tools || []).length === 0 ? (
                <p className="muted">Henüz araç kullanılmadı.</p>
              ) : (
                <table className="stat-table">
                  <thead>
                    <tr><th>Araç</th><th>Çağrı</th><th>Hata</th><th>Ort. süre</th></tr>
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
                <h3>Son hatalar</h3>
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
              <h3>Yedek</h3>
              {b?.enabled === false ? (
                <p className="muted">Otomatik yedek kapalı (BACKUP_ENABLED=false).</p>
              ) : (
                <p>{b?.last ? `Son yedek: ${fmtWhen(b.last.at)} · ${b.count} yedek duruyor (en fazla ${b.keep}).` : "Henüz yedek alınmadı; Mira günde bir kendiliğinden yedekler."}</p>
              )}
              <p className="muted mono">{b?.folder}</p>
              {!b?.include_secrets && <p className="muted">Bağlantı jetonları yedeğe girmez; geri yükledikten sonra Google ve Spotify'a yeniden bağlanırsın.</p>}
              <button type="button" className="btn sm" onClick={backupNow} disabled={backingUp}>
                {backingUp ? <Loader2 size={14} className="spin" /> : <Archive size={14} />} Şimdi yedekle
              </button>
              {backupMsg && <p className="muted" aria-live="polite">{backupMsg}</p>}
            </section>

            <section>
              <h3>Sunucu</h3>
              <dl className="about">
                <dt>Çalışma süresi</dt><dd>{fmtUptime(srv.uptime_s)}</dd>
                <dt>Bağlı cihaz</dt><dd>{srv.clients ?? "—"}</dd>
                <dt>Model</dt><dd>{srv.model}</dd>
                <dt>Güvenlik</dt><dd>{srv.security_mode}</dd>
                <dt>Google</dt><dd>{srv.google ? "bağlı" : "bağlı değil"}</dd>
                <dt>Sohbet özeti</dt><dd>{t.summaries ?? 0}</dd>
              </dl>
            </section>
          </>
        )}
      </aside>
    </div>
  );
}
