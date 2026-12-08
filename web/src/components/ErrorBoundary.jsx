import React from "react";
import { t } from "../i18n.js";

/** Arayüzde bir bileşen çökerse sayfa boş kalmasın: ne olduğunu söyle, yenileme düğmesi ver,
 *  hatayı sunucu kaydına (data/logs/mira.log) yaz ki bildirimde eklenebilsin. */
export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    const report = {
      message: String(error?.message || error).slice(0, 500),
      stack: String(error?.stack || "").slice(0, 2000),
      component: String(info?.componentStack || "").slice(0, 1500),
    };
    fetch("/api/client-error", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(report),
    }).catch(() => {});
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="crash" role="alert">
        <h1>{t("crash.title")}</h1>
        <p>{t("crash.body")}</p>
        <p className="muted">{t("crash.logBefore")}<code>data/logs/mira.log</code>{t("crash.logAfter")}</p>
        <pre>{String(this.state.error?.message || this.state.error)}</pre>
        <button type="button" className="btn btn-accent" onClick={() => window.location.reload()}>{t("crash.reload")}</button>
      </div>
    );
  }
}
