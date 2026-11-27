// Canlı sohbet: "Hey Mira" bir kez söylenir, sonra Mira her cevaptan sonra kendiliğinden yeniden dinler.
// Sohbet; bitirme sözüyle ("görüşürüz", "bu kadar"), üst üste sessiz kalınca ya da Sustur ile biter.
// Bu dosya yalnızca karar verir (saf mantık); mikrofon ve ses useMira.js'tedir.

// Bitirme sözleri: cümlenin tamamı ya da sonu bunlardan biriyse sohbet kapanır
const END_PHRASES = [
  "görüşürüz", "görüşmek üzere", "hoşça kal", "hoşçakal", "bay bay", "bye bye", "güle güle",
  "bu kadar", "şimdilik bu kadar", "tamam bu kadar", "bu kadar yeter", "yeter", "tamam yeter",
  "sohbeti bitir", "sohbeti kapat", "konuşmayı bitir", "dinlemeyi bırak", "beni dinleme", "sus artık",
  "teşekkürler bu kadar", "sağ ol bu kadar", "sağol bu kadar", "iyi geceler",
  "kapat", "kapatabilirsin", "sohbeti kapatabilirsin", "bay", "hadi bay", "kendine iyi bak",
  "yok başka bir şey", "başka bir şey yok", "yok bu kadar", "hayır bu kadar",
];

const normalize = (text) =>
  (text || "")
    .replace(/I/g, "ı")
    .replace(/İ/g, "i")
    .toLowerCase()
    .replace(/[.,!?;:…"'’]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();

/** Söz sohbeti bitirmek mi? "Tamam Mira görüşürüz" evet; "yarın görüşürüz diye not al" hayır. */
export function isEndPhrase(text, name = "Mira") {
  let said = normalize(text);
  const n = normalize(name);
  // Baştaki/sondaki hitap ve dolgu sözleri atılır
  // "tamamdır" ve "eyvallah" tek başına veda değildir (onay olabilir); başka bir vedayla birlikteyse atılır
  const filler = new Set(["tamam", "tamamdır", "eyvallah", "peki", "hadi", "o zaman", "şimdilik", "artık", "teşekkürler", "teşekkür ederim", "sağ ol", "sağol", "hey", n]);
  let changed = true;
  while (changed && said) {
    changed = false;
    for (const f of filler) {
      if (said === f) return false; // yalnızca "tamam" ya da ad: bitirme değil
      if (said.startsWith(`${f} `)) { said = said.slice(f.length + 1); changed = true; }
      if (said.endsWith(` ${f}`)) { said = said.slice(0, -(f.length + 1)); changed = true; }
    }
  }
  // Tam eşleşme: "neden bu kadar" ya da "yarın görüşürüz diye not al" sohbeti kapatmaz
  return END_PHRASES.includes(said);
}

export const MAX_SILENT_TURNS = 1; // cevaptan sonra bir kez hiç konuşulmazsa sohbet biter

/**
 * Sohbet durumu. Dönen kararlar: "send" (söyleneni gönder), "end" (sohbeti kapat),
 * "listen" (yeniden dinle), "idle" (bir şey yapma).
 */
export function createConversation({ maxSilentTurns = MAX_SILENT_TURNS, name = "Mira" } = {}) {
  const getName = typeof name === "function" ? name : () => name;
  let active = false;
  let awaitingReply = false;
  let silent = 0;

  const api = {
    get active() {
      return active;
    },
    get awaitingReply() {
      return awaitingReply;
    },
    start() {
      active = true;
      awaitingReply = false;
      silent = 0;
    },
    stop() {
      active = false;
      awaitingReply = false;
      silent = 0;
    },
    /** Dinleme bitti; said boş olabilir (kimse konuşmadı). */
    heard(said) {
      const text = (said || "").trim();
      if (!active) return text ? "send" : "idle";
      if (!text) {
        silent += 1;
        if (silent > maxSilentTurns - 1) {
          api.stop();
          return "end";
        }
        return "listen";
      }
      silent = 0;
      if (isEndPhrase(text, getName())) {
        api.stop();
        return "end";
      }
      awaitingReply = true;
      return "send";
    },
    /** Kullanıcı Mira konuşurken araya girdi: bu cevap için ayrıca yeniden dinlemeye gerek yok. */
    interrupted() {
      awaitingReply = false;
    },
    /** Mira'nın cevabı bitti ve sesi sustu. */
    replyFinished() {
      if (!active || !awaitingReply) return "idle";
      awaitingReply = false;
      return "listen";
    },
  };
  return api;
}

/**
 * Mira konuşurken kullanıcının araya girdiğini anlar: arka plan düzeyinin belirgin üstünde,
 * kesintisiz en az `minMs` süren ses. Tek bir tık, öksürük ya da alkış yetmez.
 * push(frame) her 10 ms'de bir çağrılır; konuşma algılandığında bir kez true döner.
 */
export function createBargeInDetector({ minMs = 350, ratio = 3.5, minRms = 0.02, frameMs = 10 } = {}) {
  let floor = 0.01;
  let loudFrames = 0;
  let quietFrames = 0;
  let fired = false;
  const need = Math.ceil(minMs / frameMs);

  return {
    reset() {
      loudFrames = 0;
      quietFrames = 0;
      fired = false;
    },
    push({ rms }) {
      const loud = rms > Math.max(minRms, floor * ratio);
      if (loud) {
        loudFrames += 1;
        quietFrames = 0;
      } else {
        quietFrames += 1;
        // Hecelerin arasındaki kısa boşluklar sayacı sıfırlamaz
        if (quietFrames > 8) loudFrames = 0;
        floor = Math.max(0.003, floor * 0.98 + rms * 0.02);
      }
      if (!fired && loudFrames >= need) {
        fired = true;
        return true;
      }
      return false;
    },
  };
}
