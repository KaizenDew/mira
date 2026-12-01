import assert from "node:assert/strict";
import test from "node:test";
import { wakeCommand } from "../src/wake.js";

test("yalnızca ad söylenince komut boştur (sonraki cümle dinlenir)", () => {
  for (const said of ["Hey Mira", "hey mira.", "Mira", "Hey Mira,"]) assert.equal(wakeCommand(said), "", said);
});

test("devamındaki komut ayıklanır", () => {
  assert.equal(wakeCommand("Hey Mira film zamanı"), "film zamanı");
  assert.equal(wakeCommand("Mira, Spotify'ı aç"), "Spotify'ı aç");
  assert.equal(wakeCommand("HEY MİRA sesi kıs"), "sesi kıs");
});

test("çağrı yoksa null", () => {
  assert.equal(wakeCommand("bugün hava nasıl"), null);
  assert.equal(wakeCommand("dün mira ile konuştum"), null);
});

test("adla başlayan başka kelimeler çağrı değildir (kalabalıkta yanlış açılma)", () => {
  for (const said of ["miras kalmış", "Miraç geldi mi", "hey miralay", "okey mira"]) assert.equal(wakeCommand(said), null, said);
  assert.equal(wakeCommand("tamam hey Mira sesi aç"), "tamam sesi aç");
});
