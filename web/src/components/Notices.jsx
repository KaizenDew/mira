import React, { useCallback, useEffect, useRef, useState } from "react";

/* Küçük uyarılar: seçili yapay zekâ modeli yavaşsa ve bilgisayar uygulamasının yeni sürümü çıktıysa.
   Bilgiler /api/hints'ten gelir (sunucu yalnız kayıtlı ölçümlere bakar; sürüm denetimini 12 saatte bir yapar). */

const DAY_MS = 24 * 60 * 60 * 1000;
const SLOW_KEY = "mira.hint.slow.dismissed";
const UPDATE_KEY = "mira.hint.update.dismissed";

function dismissedFor(key, id) {
  try {
    const d = JSON.parse(localStorage.getItem(key) || "null");
    return Boolean(d && d.id === id && d.until > Date.now());
  } catch {
    return false;
  }
}

function dismiss(key, id) {
  try { localStorage.setItem(key, JSON.stringify({ id, until: Date.now() + DAY_MS })); } catch { /* yoksay */ }
}

export function useHints(refreshKey) {
  const [hints, setHints] = useState({ slow_model: null, update: null });
  useEffect(() => {
    let alive = true;
    fetch("/api/hints")
      .then((r) => (r.ok ? r.json() : null))
      .then((h) => { if (alive && h) setHints(h); })
      .catch(() => {});
    return () => { alive = false; };
  }, [refreshKey]);
  return hints;
}

function slowText(s) {
  const why = s.fail_rate >= 0.3 && (s.median_first_token_s == null || s.median_first_token_s <= 15)
    ? `sık sık cevap veremiyor (son ${s.calls} denemenin %${Math.round(s.fail_rate * 100)}'i başarısız)`
    : `yavaş cevap veriyor (ortalama ${s.median_first_token_s} sn)`;
  const alt = s.faster
    ? ` Son ölçümlerde ${s.faster.provider} (${s.faster.model}) yaklaşık ${Math.max(1, s.faster.median_first_token_s)} sn'de cevap verdi.`
    : "";
  return { why, alt };
}

/** Sohbetin üstündeki bantlar. busy false'a dönünce (bir cevap bitince) yeniden bakılır. */
export default function Notices({ busy, onOpenSettings }) {
  const [tick, setTick] = useState(0);
  const wasBusy = useRef(busy);
  useEffect(() => {
    if (wasBusy.current && !busy) setTick((t) => t + 1);
    wasBusy.current = busy;
  }, [busy]);
  const { slow_model: slow, update } = useHints(tick);
  const [, rerender] = useState(0);
  const close = useCallback((key, id) => { dismiss(key, id); rerender((n) => n + 1); }, []);

  const showSlow = slow && !dismissedFor(SLOW_KEY, slow.model);
  const showUpdate = update?.available && !dismissedFor(UPDATE_KEY, update.latest);
  const text = showSlow ? slowText(slow) : null;

  return (
    <>
      {showSlow && (
        <div className="banner" role="status">
          <span>
            <b>Seçtiğin model {text.why}.</b>{text.alt} Ayarlar &gt; Yapay zekâ'dan daha hızlı bir model seçebilirsin.
          </span>
          <button type="button" className="btn btn-accent" onClick={onOpenSettings}>Ayarlara git</button>
          <button type="button" className="btn btn-quiet" onClick={() => close(SLOW_KEY, slow.model)}>Kapat</button>
        </div>
      )}
      {showUpdate && (
        <div className="banner" role="status">
          <span>
            <b>Mira'nın yeni sürümü çıktı ({update.latest}).</b> Güncellemek için Kur.bat'ı yeniden çalıştır.{" "}
            <a href={update.url} target="_blank" rel="noreferrer">Neler yeni?</a>
          </span>
          <button type="button" className="btn btn-quiet" onClick={() => close(UPDATE_KEY, update.latest)}>Kapat</button>
        </div>
      )}
    </>
  );
}

/** Ayarlar çekmecesinin altında sürüm satırı. */
export function UpdateNote() {
  const { update } = useHints(0);
  if (!update) return null;
  return (
    <section>
      <h3>Sürüm</h3>
      <p className="muted">
        Bu bilgisayardaki Mira: {update.current}.{" "}
        {update.available ? (
          <>
            Yeni sürüm çıktı ({update.latest}). Güncellemek için Kur.bat'ı yeniden çalıştır.{" "}
            <a href={update.url} target="_blank" rel="noreferrer">Neler yeni?</a>
          </>
        ) : update.disabled ? "Güncelleme denetimi kapalı (MIRA_UPDATE_CHECK=0)." : "Yeni sürüm görünmüyor."}
      </p>
    </section>
  );
}
