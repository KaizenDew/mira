import React, { useState } from "react";
import { Battery, BatteryCharging, Bell, HardDrive, StickyNote, Wifi, WifiOff } from "lucide-react";
import { getLocale, t, useLang } from "../i18n.js";

function Spark({ data, max = 100 }) {
  const w = 120;
  const h = 32;
  if (data.length < 2) return <svg className="spark" viewBox={`0 0 ${w} ${h}`} />;
  const step = w / (data.length - 1);
  const pts = data.map((v, i) => `${(i * step).toFixed(1)},${(h - (Math.min(v, max) / max) * (h - 2) - 1).toFixed(1)}`);
  return (
    <svg className="spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-hidden="true">
      <polyline points={`0,${h} ${pts.join(" ")} ${w},${h}`} className="spark-fill" />
      <polyline points={pts.join(" ")} className="spark-line" />
    </svg>
  );
}

function Meter({ label, value, sub, series }) {
  const v = Math.round(value ?? 0);
  const level = v >= 90 ? "hot" : v >= 70 ? "warm" : "";
  return (
    <div className={`meter ${level}`}>
      <div className="meter-top">
        <span className="meter-label">{label}</span>
        <span className="meter-value">{value == null ? "—" : `${v}%`}</span>
      </div>
      {series ? <Spark data={series} /> : <div className="bar"><i style={{ width: `${v}%` }} /></div>}
      {sub && <span className="meter-sub">{sub}</span>}
    </div>
  );
}

const fmtTime = (iso) => {
  try {
    const d = new Date(iso);
    return d.toLocaleString(getLocale(), { hour: "2-digit", minute: "2-digit", day: "numeric", month: "short" });
  } catch {
    return iso;
  }
};

export default function StatusPanel({ status, series, memory }) {
  useLang();
  const [tab, setTab] = useState("reminders");
  const s = status || {};
  const net = s.network || {};
  const BatteryIcon = s.battery_plugged ? BatteryCharging : Battery;

  return (
    <aside className="panel status-panel" aria-label={t("status.aria")}>
      <header className="panel-head">
        <h2>{t("status.title")}</h2>
        <span className="muted">{s.os || ""}</span>
      </header>

      <div className="clock">
        <span className="clock-time">{(s.time || "--:--").slice(0, 5)}</span>
        <span className="clock-date">{s.weekday ? `${s.weekday}, ${s.date}` : ""}</span>
      </div>

      <div className="meters">
        <Meter label={t("status.cpu")} value={s.cpu_percent} series={series.cpu} />
        <Meter label={t("status.ram")} value={s.ram_percent} series={series.ram} sub={s.ram_total_gb ? `${s.ram_used_gb} / ${s.ram_total_gb} GB` : ""} />
      </div>

      <ul className="facts">
        <li>
          <HardDrive size={14} />
          <span>{t("status.disk")}</span>
          <b>{s.disk_free_gb != null ? t("status.diskFree", { n: s.disk_free_gb }) : "—"}</b>
        </li>
        {s.battery_percent != null && (
          <li>
            <BatteryIcon size={14} />
            <span>{t("status.battery")}</span>
            <b>{s.battery_percent}%{s.battery_plugged ? t("status.charging") : ""}</b>
          </li>
        )}
        <li>
          {net.connected === false ? <WifiOff size={14} /> : <Wifi size={14} />}
          <span>{net.wifi_ssid || t("status.network")}</span>
          <b>{net.primary_ip || "—"}</b>
        </li>
      </ul>

      {s.top_processes?.length > 0 && (
        <div className="procs">
          <h3>{t("status.topProcesses")}</h3>
          {s.top_processes.slice(0, 4).map((p, i) => (
            <div key={`${p.name}-${i}`} className="proc">
              <span>{p.name.replace(/\.exe$/i, "")}</span>
              <b>{p.ram_pct}%</b>
            </div>
          ))}
        </div>
      )}

      <div className="tabs" role="tablist">
        <button type="button" role="tab" aria-selected={tab === "reminders"} className={tab === "reminders" ? "on" : ""} onClick={() => setTab("reminders")}>
          <Bell size={13} /> {t("status.reminders")} <span className="count">{memory.reminders.length}</span>
        </button>
        <button type="button" role="tab" aria-selected={tab === "notes"} className={tab === "notes" ? "on" : ""} onClick={() => setTab("notes")}>
          <StickyNote size={13} /> {t("status.notes")} <span className="count">{memory.notes.length}</span>
        </button>
      </div>
      <div className="tab-body">
        {tab === "reminders" &&
          (memory.reminders.length ? (
            memory.reminders.map((r) => (
              <div key={r.id} className="item">
                <b>{r.text}</b>
                <span>{fmtTime(r.remind_at)}</span>
              </div>
            ))
          ) : (
            <p className="empty-hint">{t("status.noReminders")}</p>
          ))}
        {tab === "notes" &&
          (memory.notes.length ? (
            memory.notes.map((n) => (
              <div key={n.id} className="item">
                <b>{n.title}</b>
                <span>{n.content}</span>
              </div>
            ))
          ) : (
            <p className="empty-hint">{t("status.noNotes")}</p>
          ))}
      </div>
    </aside>
  );
}
