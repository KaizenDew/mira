// Doğrudan konuşma (mikrofon düğmesi, iki alkış, "Hey Mira"): tarayıcının tanıma oturumu kapansa da
// kullanıcı bitirene kadar sürer. Cümleler biriktirilir, kısa bir sessizlikten sonra tek mesaj olarak gönderilir.

export const WAIT_MS = 10000; // konuşmaya başlamak için tanınan süre
export const PAUSE_MS = 1800; // sözün bittiğini anlamak için gereken sessizlik

export function createDictation({ onHeard, onDone, waitMs = WAIT_MS, pauseMs = PAUSE_MS }) {
  let active = false;
  let finals = "";
  let interim = "";
  let timer = null;

  const text = () => `${finals} ${interim}`.replace(/\s+/g, " ").trim();
  const arm = (ms) => {
    clearTimeout(timer);
    timer = setTimeout(() => api.finish(), ms);
  };

  const api = {
    get active() {
      return active;
    },
    /** seed: çağrı kelimesiyle aynı cümlede söylenen kısım */
    start(seed = "") {
      active = true;
      finals = seed;
      interim = "";
      arm(seed ? pauseMs : waitMs);
      onHeard(text());
    },
    /** SpeechRecognition onresult olayı */
    result(event) {
      if (!active) return;
      let partial = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const r = event.results[i];
        if (r.isFinal) finals += ` ${r[0].transcript}`;
        else partial += ` ${r[0].transcript}`;
      }
      interim = partial;
      if (text()) arm(pauseMs);
      onHeard(text());
    },
    /** Tanıma oturumu kapandı: kesinleşmemiş parça kaybolmasın */
    ended() {
      if (!active) return;
      finals = text();
      interim = "";
    },
    /** Konuşmayı bitirir; duyulan metni (boş olabilir) onDone'a verir */
    finish() {
      if (!active) return;
      const out = text();
      api.cancel();
      onDone(out);
    },
    cancel() {
      active = false;
      clearTimeout(timer);
      finals = "";
      interim = "";
    },
  };
  return api;
}
