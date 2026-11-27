import assert from "node:assert/strict";
import test from "node:test";
import { createBargeInDetector, createConversation, isEndPhrase } from "../src/conversation.js";

test("bitirme sözleri sohbeti kapatır", () => {
  for (const said of ["Görüşürüz", "tamam Mira görüşürüz.", "Şimdilik bu kadar", "teşekkürler bu kadar", "İyi geceler Mira", "Hey Mira yeter", "SOHBETİ BİTİR"]) {
    assert.equal(isEndPhrase(said), true, said);
  }
});

test("içinde bitirme sözü geçen istekler kapatmaz", () => {
  for (const said of ["yarın görüşürüz diye not al", "neden bu kadar pahalı", "neden bu kadar", "tamam", "Mira", "bu kadar mı", "sesi kıs", ""]) {
    assert.equal(isEndPhrase(said), false, said);
  }
});

test("cevaptan sonra yeniden dinler, bitirme sözünde kapanır", () => {
  const c = createConversation();
  c.start();
  assert.equal(c.heard("hava nasıl"), "send");
  assert.equal(c.awaitingReply, true);
  assert.equal(c.replyFinished(), "listen");
  assert.equal(c.replyFinished(), "idle"); // aynı cevap için ikinci kez dinlemeye geçmez
  assert.equal(c.heard("peki yarın"), "send");
  assert.equal(c.replyFinished(), "listen");
  assert.equal(c.heard("görüşürüz"), "end");
  assert.equal(c.active, false);
});

test("sessiz kalınca sohbet biter", () => {
  const c = createConversation();
  c.start();
  c.heard("selam");
  c.replyFinished();
  assert.equal(c.heard(""), "end");
  assert.equal(c.active, false);
});

test("izin verilen sessizlik sayısı ayarlanabilir", () => {
  const c = createConversation({ maxSilentTurns: 2 });
  c.start();
  assert.equal(c.heard("  "), "listen");
  assert.equal(c.heard("devam"), "send"); // konuşunca sayaç sıfırlanır
  c.replyFinished();
  assert.equal(c.heard(""), "listen");
  assert.equal(c.heard(""), "end");
});

test("sohbet kapalıyken normal tek seferlik dinleme gibi davranır", () => {
  const c = createConversation();
  assert.equal(c.heard("not al"), "send");
  assert.equal(c.heard(""), "idle");
  assert.equal(c.replyFinished(), "idle");
});

// ---- Araya girme ----
const frames = (rms, ms) => Array.from({ length: ms / 10 }, () => ({ rms }));
const run = (detector, list) => list.some((f) => detector.push(f));

test("sürekli konuşma araya girme sayılır, bir kez bildirilir", () => {
  const d = createBargeInDetector();
  assert.equal(run(d, frames(0.004, 1000)), false); // sessiz oda
  let fired = 0;
  for (const f of frames(0.08, 600)) if (d.push(f)) fired += 1;
  assert.equal(fired, 1);
});

test("kısa sesler (tık, öksürük) araya girme sayılmaz", () => {
  const d = createBargeInDetector();
  run(d, frames(0.004, 1000));
  assert.equal(run(d, [...frames(0.2, 150), ...frames(0.004, 300), ...frames(0.2, 150)]), false);
});

test("heceler arası kısa boşluklar konuşmayı bölmez", () => {
  const d = createBargeInDetector();
  run(d, frames(0.004, 500));
  const speech = [...frames(0.06, 150), ...frames(0.01, 50), ...frames(0.06, 150), ...frames(0.01, 50), ...frames(0.06, 150)];
  assert.equal(run(d, speech), true);
});

test("gürültülü odada eşik yükselir", () => {
  const d = createBargeInDetector();
  run(d, frames(0.03, 3000)); // sürekli fan/klima
  assert.equal(run(d, frames(0.05, 600)), false);
  d.reset();
  assert.equal(run(d, frames(0.2, 600)), true);
});

test("gerçek kullanımda duyulan vedalar", () => {
  // Gemini'nin duyduğu: "tamamdır" (tek başına onay), sonra "Hayır." (başka bir şey var mı sorusuna)
  for (const said of ["Tamamdır, görüşürüz.", "Yok başka bir şey", "kapatabilirsin", "Eyvallah görüşürüz", "Hadi bay"]) {
    assert.equal(isEndPhrase(said), true, said);
  }
  for (const said of ["tamamdır", "eyvallah", "Hayır.", "hayır"]) {
    assert.equal(isEndPhrase(said), false, said); // bunları Gemini bağlamdan anlar (end_conversation)
  }
});
