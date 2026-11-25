import React, { useEffect, useRef, useState } from "react";
import { Send, ShieldAlert, Wrench } from "lucide-react";

/** Güvenli, XSS'siz hafif Markdown (kod blokları, satır içi kod, kalın metin) */
function MarkdownText({ text }) {
  if (!text) return null;
  const blocks = text.split(/(```[\s\S]*?```)/g);

  return blocks.map((block, idx) => {
    if (block.startsWith("```") && block.endsWith("```")) {
      const inner = block.slice(3, -3).replace(/^\w+\n/, "");
      return (
        <pre key={idx}>
          <code>{inner}</code>
        </pre>
      );
    }

    const parts = block.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/g);
    return (
      <span key={idx}>
        {parts.map((p, i) => {
          if (p.startsWith("`") && p.endsWith("`")) {
            return <code key={i}>{p.slice(1, -1)}</code>;
          }
          if (p.startsWith("**") && p.endsWith("**")) {
            return <strong key={i}>{p.slice(2, -2)}</strong>;
          }
          return p;
        })}
      </span>
    );
  });
}

export default function ChatPanel({ messages, onSend, onApprove }) {
  const [input, setInput] = useState("");
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const handleSubmit = (e) => {
    e.preventDefault();
    const clean = input.trim();
    if (!clean) return;
    onSend(clean);
    setInput("");
  };

  return (
    <section className="panel chat-panel">
      <div className="messages">
        {messages.map((m) => {
          if (m.kind === "approval") {
            return (
              <div key={m.id} className="approval-card">
                <div className="approval-title">
                  <ShieldAlert size={16} />
                  <strong>Onay Gerekiyor:</strong> <code>{m.name}</code>
                </div>
                <pre>{m.arguments || "{}"}</pre>
                <div className="approval-actions">
                  {m.decision === undefined ? (
                    <>
                      <button className="btn-allow" onClick={() => onApprove(m.callId, true)}>
                        İzin Ver
                      </button>
                      <button className="btn-deny" onClick={() => onApprove(m.callId, false)}>
                        Reddet
                      </button>
                    </>
                  ) : (
                    <span className={m.decision ? "status-ok" : "status-no"}>
                      {m.decision ? "Onaylandı" : "Reddedildi"}
                    </span>
                  )}
                </div>
              </div>
            );
          }

          return (
            <div key={m.id} className={`msg ${m.role}`}>
              {m.thinking && (
                <details className="think-box">
                  <summary>Düşünme süreci</summary>
                  <div className="think-body">{m.thinking}</div>
                </details>
              )}

              {m.tools && m.tools.length > 0 && (
                <div className="tools-wrap">
                  {m.tools.map((t, idx) => (
                    <span key={idx} className="tool-pill">
                      <Wrench size={11} /> {t}
                    </span>
                  ))}
                </div>
              )}

              <div className="text-wrap">
                {m.role === "assistant" ? <MarkdownText text={m.text} /> : m.text}
              </div>
            </div>
          );
        })}
        <div ref={endRef} />
      </div>

      <form className="composer" onSubmit={handleSubmit}>
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Mira'ya bir şey sor veya komut ver… (ör: 'Sesi %40 yap', 'Masaüstünde fatura ara')"
          autoComplete="off"
        />
        <button type="submit" className="btn-primary">
          <Send size={15} /> Gönder
        </button>
      </form>
    </section>
  );
}
