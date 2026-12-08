import React, { useEffect, useRef, useState } from "react";
import { ArrowUp, ImagePlus, Mic, MicOff, Square, X } from "lucide-react";
import { MAX_IMAGES, imageFilesFrom, prepareImage } from "../images.js";
import { t, useLang } from "../i18n.js";

// Dokunmatik ekranda klavye kısayolu ipucu gereksiz ve dar ekranda yazı kutusuna sığmıyor
const TOUCH = typeof window !== "undefined" && window.matchMedia?.("(pointer: coarse)").matches;

export default function Composer({ onSend, onCancel, busy, connected, listening, speechSupported, onToggleMic, name }) {
  useLang();
  const [text, setText] = useState("");
  const [images, setImages] = useState([]);
  const [imgError, setImgError] = useState("");
  const [dragging, setDragging] = useState(false);
  const ref = useRef(null);
  const fileRef = useRef(null);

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

  const addFiles = async (files) => {
    const picked = imageFilesFrom(files);
    if (!picked.length) return;
    setImgError("");
    const room = MAX_IMAGES - images.length;
    if (room <= 0) return setImgError(t("composer.maxImages", { n: MAX_IMAGES }));
    if (picked.length > room) setImgError(t("composer.maxImagesDropped", { n: MAX_IMAGES }));
    try {
      const ready = await Promise.all(picked.slice(0, room).map((f) => prepareImage(f)));
      setImages((prev) => [...prev, ...ready].slice(0, MAX_IMAGES));
    } catch (err) {
      setImgError(err.message || t("composer.imageFailed"));
    }
    ref.current?.focus();
  };

  const submit = () => {
    if (onSend(text, images)) {
      setText("");
      setImages([]);
      setImgError("");
    }
  };

  const canSend = (text.trim() || images.length) && connected;

  return (
    <form
      className={`composer ${listening ? "is-listening" : ""} ${dragging ? "is-dragging" : ""}`}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
      onDragOver={(e) => {
        if (Array.from(e.dataTransfer?.items || []).some((i) => i.kind === "file")) {
          e.preventDefault();
          setDragging(true);
        }
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        addFiles(e.dataTransfer?.files);
      }}
    >
      {(images.length > 0 || imgError) && (
        <div className="composer-thumbs">
          {images.map((src, i) => (
            <figure key={i} className="thumb">
              <img src={src} alt={t("composer.attachedImage", { n: i + 1 })} />
              <button type="button" className="thumb-x" onClick={() => setImages((prev) => prev.filter((_, j) => j !== i))} aria-label={t("composer.removeImage")}>
                <X size={12} />
              </button>
            </figure>
          ))}
          {imgError && <span className="muted" role="alert">{imgError}</span>}
        </div>
      )}
      {speechSupported && (
        <button
          type="button"
          className={`icon-btn mic ${listening ? "on" : ""}`}
          onClick={onToggleMic}
          aria-label={listening ? t("composer.stopListening") : t("composer.talk")}
          title={listening ? t("composer.stopListening") : t("composer.talk")}
        >
          {listening ? <MicOff size={18} /> : <Mic size={18} />}
        </button>
      )}
      <button
        type="button"
        className="icon-btn"
        onClick={() => fileRef.current?.click()}
        disabled={images.length >= MAX_IMAGES}
        aria-label={t("composer.addImage")}
        title={t("composer.addImageTitle")}
      >
        <ImagePlus size={18} />
      </button>
      <input
        ref={fileRef}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/gif,image/bmp"
        multiple
        hidden
        onChange={(e) => {
          addFiles(e.target.files);
          e.target.value = "";
        }}
      />
      <textarea
        ref={ref}
        rows={1}
        value={text}
        placeholder={
          connected
            ? listening
              ? t("composer.listening")
              : images.length
                ? t("composer.askAboutImage")
                : `${t("composer.placeholder", { name })}${TOUCH ? "" : t("composer.focusHint")}`
            : t("composer.connecting")
        }
        onChange={(e) => setText(e.target.value)}
        onPaste={(e) => {
          const files = imageFilesFrom(e.clipboardData?.files);
          if (files.length) {
            e.preventDefault();
            addFiles(files);
          }
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            submit();
          }
        }}
      />
      {busy ? (
        <button type="button" className="icon-btn send stop" onClick={onCancel} aria-label={t("composer.stop")} title={t("composer.stop")}>
          <Square size={14} fill="currentColor" />
        </button>
      ) : (
        <button type="submit" className="icon-btn send" disabled={!canSend} aria-label={t("composer.send")} title={t("composer.sendTitle")}>
          <ArrowUp size={18} />
        </button>
      )}
    </form>
  );
}
