import React from "react";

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
        <h1>Arayüzde bir hata oluştu</h1>
        <p>Mira çalışmaya devam ediyor; yalnızca bu sayfa çöktü. Yenilemek çoğu zaman yeter.</p>
        <p className="muted">Ayrıntı <code>data/logs/mira.log</code> dosyasına yazıldı; hata bildirirken ekleyebilirsin.</p>
        <pre>{String(this.state.error?.message || this.state.error)}</pre>
        <button type="button" className="btn btn-accent" onClick={() => window.location.reload()}>Sayfayı yenile</button>
      </div>
    );
  }
}
