import React, { useEffect, useRef, useState } from "react";
import { ArrowUp, Mic, MicOff, Square } from "lucide-react";

export default function Composer({ onSend, onCancel, busy, connected, listening, speechSupported, onToggleMic, name }) {
  const [text, setText] = useState("");
  const ref = useRef(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [text]);

  useEffect(() => {
    const focus = (e) => {
      if (e.key === "/" && document.activeElement?.tagName !== "TEXTAREA" && document.activeElement?.tagName !== "INPUT") {
        e.preventDefault();
        ref.current?.focus();
      }
    };
    window.addEventListener("keydown", focus);
    return () => window.removeEventListener("keydown", focus);
  }, []);

  const submit = () => {
    if (onSend(text)) setText("");
  };

  return (
    <form
      className={`composer ${listening ? "is-listening" : ""}`}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      {speechSupported && (
        <button
          type="button"
          className={`icon-btn mic ${listening ? "on" : ""}`}
          onClick={onToggleMic}
          aria-label={listening ? "Dinlemeyi durdur" : "Sesle konuş"}
          title={listening ? "Dinlemeyi durdur" : "Sesle konuş"}
        >
          {listening ? <MicOff size={18} /> : <Mic size={18} />}
        </button>
      )}
      <textarea
        ref={ref}
        rows={1}
        value={text}
        placeholder={connected ? (listening ? "Dinliyorum…" : `${name}'ya bir şey söyle…  ( / ile odaklan )`) : "Sunucuya bağlanılıyor…"}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            submit();
          }
        }}
      />
      {busy ? (
        <button type="button" className="icon-btn send stop" onClick={onCancel} aria-label="Durdur" title="Durdur">
          <Square size={14} fill="currentColor" />
        </button>
      ) : (
        <button type="submit" className="icon-btn send" disabled={!text.trim() || !connected} aria-label="Gönder" title="Gönder (Enter)">
          <ArrowUp size={18} />
        </button>
      )}
    </form>
  );
}
