import React, { useState } from "react";
import { Mic, MicOff, Plus, Sparkles } from "lucide-react";

const STATIC_ACTIONS = [
  { name: "Ekranıma Bak", prompt: "Ekranıma bak ve ne gördüğünü kısaca özetle." },
  { name: "Panoyu Özetle", prompt: "Panomdaki metni oku ve kısaca özetle." },
  { name: "Müzik Aç", prompt: "YouTube'da rahatlatıcı çalışma müziği aç." },
];

export default function MiraCore({
  reactorState,
  reactorLabel,
  listening,
  speechSupported,
  routines,
  onToggleMic,
  onRunPrompt,
  onAddRoutine,
}) {
  const [showForm, setShowForm] = useState(false);
  const [rName, setRName] = useState("");
  const [rPrompt, setRPrompt] = useState("");

  const handleSave = async (e) => {
    e.preventDefault();
    if (!rName.trim() || !rPrompt.trim()) return;
    await onAddRoutine(rName.trim(), rPrompt.trim());
    setRName("");
    setRPrompt("");
    setShowForm(false);
  };

  return (
    <section className="panel core-panel">
      <div className="core-wrap">
        <div className="reactor" data-state={reactorState}>
          <div className="ring ring-1" />
          <div className="ring ring-2" />
          <div className="ring ring-3" />
          <button
            className="core-btn"
            onClick={onToggleMic}
            disabled={!speechSupported}
            title={listening ? "Dinlemeyi durdur" : "Konuşmak için tıkla"}
          >
            {listening ? <MicOff size={20} /> : <Mic size={20} />}
            <span className="core-label">{reactorLabel}</span>
          </button>
        </div>
        <p className="hint">
          {speechSupported
            ? "Konuşmak için çekirdeğe tıkla veya aşağıdan yaz"
            : "Tarayıcı ses tanımayı desteklemiyor (Edge/Chrome kullan)"}
        </p>
      </div>

      <div className="quick-block">
        <div className="card-head">
          <h2>
            <Sparkles size={13} /> Rutinler & Komutlar
          </h2>
          <button
            className="icon-btn"
            onClick={() => setShowForm((v) => !v)}
            title="Yeni rutin ekle"
          >
            <Plus size={14} />
          </button>
        </div>

        {showForm && (
          <form className="routine-form" onSubmit={handleSave}>
            <input
              type="text"
              placeholder="Rutin adı (ör: Oyun Modu)"
              value={rName}
              onChange={(e) => setRName(e.target.value)}
            />
            <input
              type="text"
              placeholder="Ne yapsın? (ör: Sesi %70 yap, Discord aç)"
              value={rPrompt}
              onChange={(e) => setRPrompt(e.target.value)}
            />
            <button type="submit" className="btn-primary btn-sm">Kaydet</button>
          </form>
        )}

        <div className="quick-grid">
          {(routines || []).map((r) => (
            <button
              key={`r-${r.name}`}
              className="chip chip-routine"
              title={r.prompt}
              onClick={() => onRunPrompt(r.prompt)}
            >
              {r.name}
            </button>
          ))}
          {STATIC_ACTIONS.map((a) => (
            <button
              key={`s-${a.name}`}
              className="chip"
              title={a.prompt}
              onClick={() => onRunPrompt(a.prompt)}
            >
              {a.name}
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}
