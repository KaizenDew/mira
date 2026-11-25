import React, { useState } from "react";
import { Cpu, Clock, FileText, Activity, Wifi, Calendar } from "lucide-react";

function toneFor(pct) {
  if (pct >= 85) return "danger";
  if (pct >= 60) return "warn";
  return "ok";
}

function MetricCard({ label, valueText, subText, percent }) {
  const clamped = Math.min(100, Math.max(0, percent || 0));
  return (
    <div className="metric-card">
      <div className="metric-top">
        <span className="metric-label">{label}</span>
        <span className={`metric-val ${toneFor(clamped)}`}>{valueText}</span>
      </div>
      <div className="bar">
        <div className={`fill ${toneFor(clamped)}`} style={{ width: `${clamped}%` }} />
      </div>
      {subText && <div className="metric-sub">{subText}</div>}
    </div>
  );
}

export default function TelemetrySidebar({ status, reminders, notes }) {
  const [tab, setTab] = useState("reminders");

  return (
    <aside className="panel side-panel">
      <div className="section-block">
        <div className="section-head">
          <h2>
            <Cpu size={13} /> Sistem Telemetrisi
          </h2>
          <span className="muted">{status?.os || "—"}</span>
        </div>

        <div className="metrics-grid">
          <MetricCard
            label="CPU"
            valueText={`${status?.cpu_percent ?? 0}%`}
            percent={status?.cpu_percent}
          />
          <MetricCard
            label="RAM"
            valueText={`${status?.ram_percent ?? 0}%`}
            subText={status ? `${status.ram_used_gb} / ${status.ram_total_gb} GB` : ""}
            percent={status?.ram_percent}
          />
          <MetricCard
            label="Disk"
            valueText={`${status?.disk_percent ?? 0}%`}
            subText={status ? `${status.disk_free_gb} GB boş` : ""}
            percent={status?.disk_percent}
          />
          {status?.battery_percent !== null && status?.battery_percent !== undefined && (
            <MetricCard
              label="Pil"
              valueText={`${status.battery_percent}%`}
              subText={status.battery_plugged ? "Şarjda ⚡" : "Pilde"}
              percent={status.battery_percent}
            />
          )}
        </div>

        {status?.date && (
          <div className="proc-box" style={{ marginTop: 8 }}>
            <div className="proc-row">
              <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                <Calendar size={11} /> {status.date} ({status.weekday})
              </span>
              <span className="muted">{status.time}</span>
            </div>
            {status?.network && (
              <div className="proc-row">
                <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                  <Wifi size={11} /> {status.network.wifi_ssid || (status.network.connected ? "Ethernet" : "Çevrimdışı")}
                </span>
                <span className="muted">{status.network.primary_ip}</span>
              </div>
            )}
          </div>
        )}

        {status?.top_processes && status.top_processes.length > 0 && (
          <div className="proc-box">
            <div className="proc-head">
              <Activity size={12} /> Yoğun Uygulamalar
            </div>
            {status.top_processes.slice(0, 3).map((p, idx) => (
              <div key={idx} className="proc-row">
                <span>{p.name}</span>
                <span className="muted">{p.ram_pct}% RAM</span>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="section-block memory-block">
        <div className="tabs">
          <button
            className={`tab-btn ${tab === "reminders" ? "active" : ""}`}
            onClick={() => setTab("reminders")}
          >
            <Clock size={13} /> Hatırlatma <span>{reminders.length}</span>
          </button>
          <button
            className={`tab-btn ${tab === "notes" ? "active" : ""}`}
            onClick={() => setTab("notes")}
          >
            <FileText size={13} /> Notlar <span>{notes.length}</span>
          </button>
        </div>

        {tab === "reminders" ? (
          <ul className="mini-list">
            {reminders.length === 0 ? (
              <li className="empty-item">Bekleyen hatırlatıcı yok.</li>
            ) : (
              reminders.map((r) => (
                <li key={r.id}>
                  <strong>{r.text}</strong>
                  <div className="muted">{r.remind_at.replace("T", " ")}</div>
                </li>
              ))
            )}
          </ul>
        ) : (
          <ul className="mini-list">
            {notes.length === 0 ? (
              <li className="empty-item">Henüz kayıtlı not yok.</li>
            ) : (
              notes.slice(0, 8).map((n) => (
                <li key={n.id}>
                  <strong>{n.title}</strong>
                  <div className="muted">{n.content.slice(0, 85)}</div>
                </li>
              ))
            )}
          </ul>
        )}
      </div>
    </aside>
  );
}
