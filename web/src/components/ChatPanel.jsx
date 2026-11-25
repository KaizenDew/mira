import React, { useEffect, useRef, useState } from "react";
import { Send, ShieldAlert, Wrench, Copy, Check, Mic, Sparkles, Monitor, Cpu, Sun } from "lucide-react";

const STARTERS = [
  { icon: Sun, title: "Günaydın Özeti", desc: "Hava durumu, saat ve hatırlatmalar", prompt: "Günaydın Mira, bugünkü özetimi ver." },
  { icon: Cpu, title: "Sistem Durumu", desc: "CPU, RAM ve en yoğun uygulamalar", prompt: "Bilgisayarımın anlık sistem durumunu kontrol et." },
  { icon: Monitor, title: "Ekranımı İncele", desc: "Ekrandaki pencere veya hatayı yorumla", prompt: "Ekranıma bak ve ne gördüğünü kısaca özetle." },
  { icon: Sparkles, title: "Teknoloji Haberleri", desc: "Günün öne çıkan gelişmeleri", prompt: "Bugünün öne çıkan teknoloji haberlerini ara ve 3 kısa maddede özetle." },
];

function CodeBlock({ code }) {
  const [copied, setCopied] = useState(false);
  const handleCopy = () => {
    navigator.clipboard?.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };
  return (
    <div className="code-block">
      <button className="copy-btn" onClick={handleCopy} title="Kodu kopyala">
        {copied ? <Check size={12} /> : <Copy size={12} />} {copied ? "Kopyalandı" : "Kopyala"}
      </button>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  );
}

function MarkdownText({ text }) {
  if (!text) return null;
  const blocks = text.split(/(```[\s\S]*?```)/g);

  return blocks.map((block, idx) => {
    if (block.startsWith("```") && block.endsWith("```")) {
      const inner = block.slice(3, -3).replace(/^\w+\n/, "");
      return <CodeBlock key={idx} code={inner} />;
    }

    const parts = block.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/g);
    return (
      <span key={idx}>
        {parts.map((p, i) => {
          if (p.startsWith("`") && p.endsWith("`")) return <code key={i}>{p.slice(1, -1)}</code>;
          if (p.startsWith("**") && p.endsWith("**")) return <strong key={i}>{p.slice(2, -2)}</strong>;
          return p;
        })}
      </span>
    );
  });
}

export default function ChatPanel({ assistantName, messages, listening, onSend, onApprove, onToggleMic }) {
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

  const showHero = messages.length <= 1 && messages[0]?.isWelcome;

  return (
    <section className="panel chat-panel">
      <div className="messages">
        {showHero ? (
          <div className="hero-empty">
            <div className="hero-badge">NVIDIA Nemotron 3 Ultra · Canlı Ses & PC Kontrol</div>
            <h2>Merhaba, ben {assistantName || "Mira"}.</h2>
            <p>Konuşarak veya yazarak bilgisayarını kontrol edebilir, ekranını yorumlatabilir ve notlarını yönetebilirsin.</p>
            <div className="starter-grid">
              {STARTERS.map((s) => {
                const Icon = s.icon;
                return (
                  <button key={s.title} className="starter-card" onClick={() => onSend(s.prompt)}>
                    <div className="starter-ico">
                      <Icon size={16} />
                    </div>
                    <div>
                      <div className="starter-title">{s.title}</div>
                      <div className="starter-desc">{s.desc}</div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        ) : (
          messages.map((m) => {
            if (m.kind === "approval") {
              return (
                <div key={m.id} className="approval-card">
                  <div className="approval-title">
                    <ShieldAlert size={16} />
                    <strong>Güvenlik Onayı:</strong> <code>{m.name}</code>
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
                        {m.decision ? "✓ Onaylandı" : "✕ Reddedildi"}
                      </span>
                    )}
                  </div>
                </div>
              );
            }

            if (m.role === "system-note") {
              return (
                <div key={m.id} className="msg system-note">
                  {m.text}
                </div>
              );
            }

            return (
              <div key={m.id} className={`msg-row ${m.role}`}>
                {m.role === "assistant" && <div className="avatar-mira">M</div>}
                <div className={`msg ${m.role}`}>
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
              </div>
            );
          })
        )}
        <div ref={endRef} />
      </div>

      <div className="composer-wrap">
        <form className="composer" onSubmit={handleSubmit}>
          <button
            type="button"
            className={`composer-mic ${listening ? "active" : ""}`}
            onClick={onToggleMic}
            title="Sesli komut"
          >
            <Mic size={16} />
          </button>
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Mira'ya yaz veya konuş… (ör: 'Sesi %40 yap', '10 dk sonra su içmeyi hatırlat')"
            autoComplete="off"
          />
          <button type="submit" className="btn-send" disabled={!input.trim()}>
            <Send size={15} />
          </button>
        </form>
      </div>
    </section>
  );
}
