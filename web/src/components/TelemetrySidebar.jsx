import React from "react";
import { Cpu, Clock, FileText } from "lucide-react";

function MetricBar({ label, valueText, percent }) {
  return (
    <div className="metric">
      <div className="metric-row">
        <span>{label}</span>
        <span>{valueText}</span>
      </div>
      <div className="bar">
        <div className="fill" style={{ width: `${Math.min(100, Math.max(0, percent || 0))}%` }} />
      </div>
    </div>
  );
}

export default function TelemetrySidebar({ status, reminders, notes }) {
  return (
    <aside className="panel side-panel">
      <div className="card">
        <div className="card-head">
          <h2>
            <Cpu size={13} /> Sistem Telemetrisi
          </h2>
          <span className="muted">{status?.os || "—"}</span>
        </div>

        <MetricBar
          label="CPU"
          valueText={`${status?.cpu_percent ?? 0}%`}
          percent={status?.cpu_percent}
        />
        <MetricBar
          label="RAM"
          valueText={
            status
              ? `${status.ram_percent}% (${status.ram_used_gb}/${status.ram_total_gb} GB)`
              : "0%"
          }
          percent={status?.ram_percent}
        />
        <MetricBar
          label="Disk"
          valueText={
            status ? `${status.disk_percent}% (${status.disk_free_gb} GB boş)` : "0%"
          }
          percent={status?.disk_percent}
        />
        {status?.battery_percent !== null && status?.battery_percent !== undefined && (
          <MetricBar
            label="Pil"
            valueText={`${status.battery_percent}%${status.battery_plugged ? " ⚡" : ""}`}
            percent={status.battery_percent}
          />
        )}
      </div>

      <div className="card">
        <div className="card-head">
          <h2>
            <Clock size={13} /> Hatırlatıcılar
          </h2>
          <span className="muted">{reminders.length}</span>
        </div>
        <ul className="mini-list">
          {reminders.length === 0 ? (
            <li className="muted">Bekleyen hatırlatıcı yok.</li>
          ) : (
            reminders.map((r) => (
              <li key={r.id}>
                <strong>{r.text}</strong>
                <div className="muted">{r.remind_at.replace("T", " ")}</div>
              </li>
            ))
          )}
        </ul>
      </div>

      <div className="card">
        <div className="card-head">
          <h2>
            <FileText size={13} /> Son Notlar
          </h2>
          <span className="muted">{notes.length}</span>
        </div>
        <ul className="mini-list">
          {notes.length === 0 ? (
            <li className="muted">Henüz not yok.</li>
          ) : (
            notes.slice(0, 6).map((n) => (
              <li key={n.id}>
                <strong>{n.title}</strong>
                <div className="muted">{n.content.slice(0, 75)}</div>
              </li>
            ))
          )}
        </ul>
      </div>
    </aside>
  );
}
