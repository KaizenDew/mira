package com.mira.assistant.device

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CommandParserTest {
    private fun p(s: String) = CommandParser.parse(s)

    @Test fun timers() {
        assertEquals(Command.Timer(300), p("5 dakikalık zamanlayıcı kur"))
        assertEquals(Command.Timer(900), p("On beş dakika zamanlayıcı"))
        assertEquals(Command.Timer(1800), p("yarım saatlik sayaç başlat"))
        assertEquals(Command.Timer(5400), p("zamanlayıcıyı 1 saat 30 dakikaya kur"))
        assertEquals(Command.Timer(90), p("bir buçuk dakika geri sayım"))
    }

    @Test fun alarms() {
        assertEquals(Command.Alarm(7, 30), p("Yarın sabah 7:30'a alarm kur"))
        assertEquals(Command.Alarm(19, 0), p("akşam 7'de alarm kur"))
        assertEquals(Command.Alarm(6, 45), p("beni 6.45'te uyandır"))
        assertEquals(Command.Alarm(8, 30), p("sekiz buçuğa alarm"))
        assertNull(p("10 dakika sonra alarm çal"))
        assertNull(p("alarm kur"))
    }

    @Test fun torchAndBattery() {
        assertEquals(Command.Torch(true), p("feneri aç"))
        assertEquals(Command.Torch(false), p("el fenerini kapat"))
        assertEquals(Command.Battery, p("telefonun şarjı kaç"))
        assertNull(p("bilgisayarın pili ne durumda"))
    }

    @Test fun phoneAppsNeedTheWordPhone() {
        assertEquals(Command.OpenApp("whatsapp"), p("telefonda WhatsApp'ı aç"))
        assertEquals(Command.OpenApp("instagram"), p("telefonumda instagram uygulamasını aç"))
        assertNull(p("Chrome'u aç")) // bilgisayar komutu
    }

    @Test fun navigation() {
        assertEquals(Command.Navigate("kadıköy"), p("Kadıköy'e yol tarifi"))
        assertEquals(Command.Navigate("ev"), p("eve nasıl giderim"))
        assertEquals(Command.Navigate("taksim"), p("taksime navigasyon başlat"))
    }

    @Test fun calls() {
        assertEquals(Command.Call("annemi"), p("annemi ara"))
        assertEquals(Command.Call("ahmet"), p("Ahmet'i ara"))
        assertNull(p("spotify'da tarkan ara"))
        assertNull(p("internette en yakın eczaneyi ara"))
        assertEquals(listOf("annemi", "annem"), CommandParser.nameStems("annemi"))
        assertEquals(listOf("anneme", "annem"), CommandParser.nameStems("anneme"))
        assertEquals("ahmet", CommandParser.nameStems("ahmete").last())
    }

    @Test fun ordinaryQuestionsGoToTheServer() {
        assertNull(p("bugün hava nasıl"))
        assertNull(p("bilgisayarımın durumu nasıl"))
        assertNull(p("yarın 9'da toplantıyı hatırlat"))
    }

    @Test fun phoneSound() {
        assertEquals(Command.Volume(-1), p("telefonun sesini kıs"))
        assertEquals(Command.Volume(1), p("Telefonun sesini aç"))
        assertEquals(Command.Volume(0), p("telefonun sesini kapat"))
        assertEquals(Command.Volume(0, 40), p("telefonun sesini yüzde kırk yap"))
        assertEquals(Command.Volume(0, 100), p("telefonun sesini sonuna kadar aç"))
        assertEquals(Command.Volume(0, 50), p("sesi yarıya indir"))
        assertEquals(Command.Ringer(RingerMode.Silent), p("telefonu sessize al"))
        assertEquals(Command.Ringer(RingerMode.Vibrate), p("telefonu titreşime al"))
        assertEquals(Command.Ringer(RingerMode.Normal), p("telefonu sessizden çıkar"))
        assertEquals(Command.Volume(-1), p("sesi kıs")) // telefon önce
        assertEquals(Command.Volume(0, 30), p("sesi yüzde 30 yap"))
        assertNull(p("bilgisayarın sesini aç"))
        assertEquals(Command.Battery, p("telefonun şarjı kaç"))
    }

    @Test fun callNumbersAndCallBack() {
        assertEquals(Command.Call("annemi", speaker = true), p("annemi hoparlörden ara"))
        assertEquals(Command.Call("ahmet"), p("Ahmet'i geri ara"))
        assertEquals(Command.CallNumber("05321234567"), p("0532 123 45 67'yi ara"))
        assertEquals(Command.CallNumber("05321234567"), p("05321234567 numarasını ara"))
        assertEquals(Command.CallNumber("112"), p("112'yi ara"))
        assertEquals(Command.CallBack(), p("son arayanı geri ara"))
        assertEquals(Command.CallBack(), p("beni son arayanı ara"))
        assertEquals(Command.CallBack(speaker = true), p("son arayanı hoparlörden ara"))
        assertNull(p("spotify'da tarkan ara"))
        assertNull(p("2024 haberlerini ara"))
    }
}
