import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Bell, Check, ChevronRight, Loader2, ShieldAlert, X } from "lucide-react";
import StreamingText from "./StreamingText.jsx";
import { prettyArgs, toolLabel } from "../labels.js";

function ToolTrail({ tools }) {
  if (!tools?.length) return null;
  return (
    <ul className="tool-trail">
      {tools.map((t) => (
        <li key={t.id} className={`tool tool-${t.state}`} title={t.detail || prettyArgs(t.args)}>
          {t.state === "running" ? <Loader2 size={13} className="spin" /> : t.state === "ok" ? <Check size={13} /> : <X size={13} />}
          <span>{toolLabel(t.name)}</span>
          {t.state === "fail" && t.detail ? <em>{t.detail}</em> : null}
        </li>
      ))}
    </ul>
  );
}

function Thought({ text }) {
  const [open, setOpen] = useState(false);
  if (!text?.trim()) return null;
  return (
    <div className={`thought ${open ? "open" : ""}`}>
      <button type="button" onClick={() => setOpen((o) => !o)}>
        <ChevronRight size={13} /> Düşünce süreci
      </button>
      {open && <p>{text}</p>}
    </div>
  );
}

function Approval({ m, onApprove }) {
  const pending = m.decision === null;
  return (
    <div className={`approval ${pending ? "pending" : ""}`}>
      <div className="approval-head">
        <ShieldAlert size={16} />
        <strong>{toolLabel(m.name)}</strong>
        <span>için iznin gerekiyor</span>
      </div>
      <pre>{prettyArgs(m.args)}</pre>
      {pending ? (
        <div className="approval-actions">
          <button type="button" className="btn btn-quiet" onClick={() => onApprove(m.callId, false)}>Reddet</button>
          <button type="button" className="btn btn-accent" onClick={() => onApprove(m.callId, true)}>İzin ver</button>
        </div>
      ) : (
        <p className="approval-result">
          {m.decision === true ? "İzin verildi" : m.decision === "timeout" ? "Süre doldu, çalıştırılmadı" : "Reddedildi"}
        </p>
      )}
    </div>
  );
}

export default function Transcript({ messages, name, onApprove, onSuggest, routines }) {
  const boxRef = useRef(null);
  const stickRef = useRef(true);

  // Kullanıcı yukarı kaydırmadıysa en altta kal; zorla scrollIntoView yerine scrollTop kullan (titremez)
  const onScroll = () => {
    const el = boxRef.current;
    if (el) stickRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  };
  const stick = useCallback(() => {
    const el = boxRef.current;
    if (el && stickRef.current) el.scrollTop = el.scrollHeight;
  }, []);

  useEffect(() => {
    const last = messages[messages.length - 1];
    if (last?.role === "user") stickRef.current = true; // yeni soru: her zaman en alta in
    stick();
  }, [messages, stick]);

  if (!messages.length) {
    const hour = new Date().getHours();
    const greet = hour < 6 ? "İyi geceler" : hour < 12 ? "Günaydın" : hour < 18 ? "İyi günler" : "İyi akşamlar";
    const ideas = [
      ...routines.slice(0, 2).map((r) => r.prompt),
      "Bilgisayarımın durumu nasıl?",
      "10 dakika sonra su içmemi hatırlat",
      "VS Code ile Chrome'u yan yana koy",
    ].slice(0, 4);
    return (
      <div className="transcript empty">
        <div className="welcome">
          <p className="eyebrow">{greet}</p>
          <h1>Ne yapalım?</h1>
          <p className="welcome-sub">{name} bilgisayarını senin yerine kullanabilir: uygulama açar, müzik çalar, ekranına bakar, hatırlatır.</p>
          <div className="ideas">
            {ideas.map((t) => (
              // Kartlarda sondaki nokta atılır (bazıları soru, bazıları rutin metni): görünüm tutarlı olsun
              <button type="button" key={t} onClick={() => onSuggest(t)}>{t.replace(/\.\s*$/, "")}</button>
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="transcript" ref={boxRef} onScroll={onScroll}>
      <div className="transcript-inner">
        {messages.map((m) => {
          if (m.kind === "approval") return <Approval key={m.id} m={m} onApprove={onApprove} />;
          if (m.role === "note") {
            const Icon = m.tone === "reminder" || m.tone === "interject" ? Bell : AlertTriangle;
            return (
              <div key={m.id} className={`note note-${m.tone}`}>
                {m.tone !== "muted" && <Icon size={14} />} {m.text}
              </div>
            );
          }
          if (m.role === "user") {
            return (
              <div key={m.id} className="turn turn-user">
                {m.images?.length > 0 && (
                  <div className="turn-images">
                    {m.images.map((src, i) => <img key={i} src={src} alt={`Gönderilen görsel ${i + 1}`} />)}
                  </div>
                )}
                {m.text && <p>{m.text}</p>}
              </div>
            );
          }
          const empty = !m.text && !m.tools?.length;
          return (
            <div key={m.id} className="turn turn-mira">
              <span className="speaker">{name}</span>
              <Thought text={m.thought} />
              <ToolTrail tools={m.tools} />
              {empty && m.streaming ? (
                <div className="mira-text"><span className="dots"><i /><i /><i /></span></div>
              ) : (
                <StreamingText text={m.text} streaming={m.streaming} onProgress={stick} />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
