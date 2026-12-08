import React, { useEffect, useMemo, useRef, useState } from "react";
import { CornerDownLeft, Search } from "lucide-react";
import { t, useLang } from "../i18n.js";

// Ctrl+K: rutinler, profiller, hazır komutlar ve ayarlar tek yerde. Yazdığın şey hiçbirine
// uymuyorsa Enter doğrudan Mira'ya gönderir.
export default function CommandPalette({ open, onClose, mira, onOpenSettings, onOpenStats, onToggleTheme }) {
  const lang = useLang();
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);
  const inputRef = useRef(null);

  useEffect(() => {
    if (open) {
      setQ("");
      setIdx(0);
      setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [open]);

  const items = useMemo(() => {
    const list = [
      ...mira.memory.routines.map((r) => ({ group: t("palette.groupSkill"), label: r.name, hint: r.prompt, run: () => mira.send(r.prompt) })),
      ...mira.memory.profiles.map((p) => ({ group: t("palette.groupProfile"), label: t("palette.startProfile", { name: p.name }), hint: (p.apps || []).join(", "), run: () => mira.send(t("presence.startProfilePrompt", { name: p.name })) })),
      { group: t("palette.groupCommand"), label: t("palette.lookAtScreen"), run: () => mira.send(t("palette.lookAtScreenPrompt")) },
      { group: t("palette.groupCommand"), label: t("palette.scan"), run: () => mira.send(t("palette.scanPrompt")) },
      { group: t("palette.groupCommand"), label: t("palette.nowPlaying"), run: () => mira.send(t("palette.nowPlayingPrompt")) },
      { group: t("palette.groupCommand"), label: t("palette.briefing"), run: () => mira.send(t("palette.briefingPrompt")) },
      { group: t("palette.groupSetting"), label: mira.speak ? t("palette.speakOff") : t("palette.speakOn"), run: () => mira.setSpeak(!mira.speak) },
      { group: t("palette.groupSetting"), label: mira.wakeMode ? t("palette.wakeOff", { name: mira.config.assistant_name }) : t("palette.wakeOn", { name: mira.config.assistant_name }), run: () => mira.toggleWake(!mira.wakeMode) },
      { group: t("palette.groupSetting"), label: t("top.toggleTheme"), run: onToggleTheme },
      { group: t("palette.groupSetting"), label: t("palette.voiceSettings"), run: onOpenSettings },
      { group: t("palette.groupSetting"), label: t("top.stats"), hint: t("palette.statsHint"), run: onOpenStats },
      { group: t("palette.groupSetting"), label: t("palette.statsMore"), hint: t("palette.statsHint"), run: onOpenStats },
      { group: t("palette.groupSetting"), label: t("top.clearChat"), run: mira.clear },
    ];
    const needle = q.trim().toLocaleLowerCase("tr");
    if (!needle) return list;
    return list.filter((i) => `${i.label} ${i.hint || ""} ${i.group}`.toLocaleLowerCase("tr").includes(needle));
  }, [mira, q, onOpenSettings, onOpenStats, onToggleTheme, lang]);

  useEffect(() => { setIdx(0); }, [q]);

  if (!open) return null;

  const run = (item) => {
    onClose();
    if (item) item.run();
    else if (q.trim()) mira.send(q);
  };

  return (
    <div className="scrim" onMouseDown={onClose}>
      <div className="palette" role="dialog" aria-label={t("palette.aria")} onMouseDown={(e) => e.stopPropagation()}>
        <div className="palette-input">
          <Search size={16} />
          <input
            ref={inputRef}
            value={q}
            placeholder={t("palette.placeholder")}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(i + 1, items.length - 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(i - 1, 0)); }
              else if (e.key === "Enter") { e.preventDefault(); run(items[idx]); }
              else if (e.key === "Escape") onClose();
            }}
          />
          <kbd>Esc</kbd>
        </div>
        <ul className="palette-list">
          {items.map((it, i) => (
            <li key={`${it.group}-${it.label}`}>
              <button type="button" className={i === idx ? "on" : ""} onMouseEnter={() => setIdx(i)} onClick={() => run(it)}>
                <span className="pg">{it.group}</span>
                <span className="pl">{it.label}</span>
                {it.hint && <span className="ph">{it.hint}</span>}
                {i === idx && <CornerDownLeft size={13} className="pe" />}
              </button>
            </li>
          ))}
          {!items.length && q.trim() && (
            <li className="palette-send">
              <button type="button" className="on" onClick={() => run(null)}>
                <span className="pg">{t("palette.groupSend")}</span>
                <span className="pl">“{q.trim()}”</span>
                <CornerDownLeft size={13} className="pe" />
              </button>
            </li>
          )}
        </ul>
      </div>
    </div>
  );
}
