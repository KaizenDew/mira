// Arayüz dili (Türkçe / English), bağımlılıksız küçük bir katman.
//
// Dil seçimi: Ayarlar'da seçilen dil localStorage'da ("mira.lang") saklanır. Kayıtlı seçim yoksa
// arayüz Türkçe açılır. Tarayıcı dili (navigator.language) bilerek kullanılmıyor: Mira Türkçe
// konuşuyor ve birçok kullanıcı İngilizce Windows/tarayıcı kullanıyor; arayüz kendiliğinden
// İngilizceye dönmesin. Sunucu şu an bir arayüz dili ayarı göndermiyor.
//
// Kullanım: `t("anahtar", { ad: değer })`. Metin gösteren her bileşen en başta `useLang()` çağırır
// ki dil değişince yeniden çizilsin.
import React from "react";
import tr from "./locales/tr.js";
import en from "./locales/en.js";

export const LANGUAGES = [
  { id: "tr", label: "Türkçe", locale: "tr-TR" },
  { id: "en", label: "English", locale: "en-US" },
];
const DICTS = { tr, en };
const STORAGE_KEY = "mira.lang";
export const DEFAULT_LANG = "tr";

function initialLang() {
  try {
    const saved = globalThis.localStorage?.getItem(STORAGE_KEY);
    if (saved && DICTS[saved]) return saved;
  } catch {
    /* gizli mod */
  }
  return DEFAULT_LANG;
}

let current = initialLang();
const listeners = new Set();

const applyDocumentLang = () => {
  if (typeof document !== "undefined") document.documentElement.lang = current;
};
applyDocumentLang();

export const getLang = () => current;

/** Tarih/sayı biçimleri için Intl yerel ayarı ("tr-TR" / "en-US"). */
export const getLocale = () => LANGUAGES.find((l) => l.id === current)?.locale || "tr-TR";

export function setLang(lang) {
  if (!DICTS[lang] || lang === current) return;
  current = lang;
  try {
    globalThis.localStorage?.setItem(STORAGE_KEY, lang);
  } catch {
    /* gizli mod */
  }
  applyDocumentLang();
  listeners.forEach((fn) => fn());
}

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Anahtarın seçili dildeki metni; yoksa Türkçesi, o da yoksa anahtarın kendisi. */
export function t(key, vars) {
  const text = DICTS[current][key] ?? tr[key] ?? key;
  if (!vars) return text;
  return text.replace(/\{(\w+)\}/g, (m, name) => (vars[name] === undefined || vars[name] === null ? m : String(vars[name])));
}

/** Seçili dil; dil değişince bileşeni yeniden çizer. */
export function useLang() {
  return React.useSyncExternalStore(subscribe, getLang, getLang);
}

/** Çeviri işlevi; dil değişince bileşeni yeniden çizer. */
export function useT() {
  useLang();
  return t;
}
