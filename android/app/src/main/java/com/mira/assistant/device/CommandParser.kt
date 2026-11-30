package com.mira.assistant.device

import java.util.Locale

/** Telefonda, sunucuya gitmeden anında yapılabilecek komutlar. */
sealed interface Command {
    data class Timer(val seconds: Int) : Command
    data class Alarm(val hour: Int, val minute: Int) : Command
    data class Torch(val on: Boolean) : Command
    data object Battery : Command
    data class OpenApp(val name: String) : Command
    data class Navigate(val place: String) : Command
    data class Call(val name: String, val speaker: Boolean = false) : Command
    data class CallNumber(val number: String, val speaker: Boolean = false) : Command
    /** Son gelen (ya da cevapsız) aramayı geri ara. */
    data class CallBack(val speaker: Boolean = false) : Command
    /** Medya sesi: +1 aç, -1 kıs, 0 kapat; percent doluysa o seviyeye ayarla. */
    data class Volume(val step: Int, val percent: Int? = null) : Command
    data class Ringer(val mode: RingerMode) : Command
}

enum class RingerMode { Silent, Vibrate, Normal }

/**
 * Türkçe cümleden telefon komutu çıkarır. Emin olmadığı her cümlede null döner ve cümle
 * bilgisayardaki Mira'ya gider: "Chrome'u aç" bilgisayar içindir, telefonda açmak için
 * "telefonda Chrome'u aç" denir.
 */
object CommandParser {
    private val tr = Locale("tr", "TR")
    private val ones = mapOf("bir" to 1, "iki" to 2, "üç" to 3, "dört" to 4, "beş" to 5, "altı" to 6, "yedi" to 7, "sekiz" to 8, "dokuz" to 9)
    private val tens = mapOf("on" to 10, "yirmi" to 20, "otuz" to 30, "kırk" to 40, "elli" to 50)

    fun parse(raw: String): Command? {
        val t = clean(raw)
        if (t.isEmpty()) return null
        return timer(t) ?: alarm(t) ?: torch(t) ?: battery(t) ?: phoneSound(t) ?: openApp(t) ?: navigate(t) ?: call(t)
    }

    fun clean(s: String): String = s.lowercase(tr)
        .replace('’', '\'')
        .replace(Regex("[.!?,;]+"), " ")
        .replace(Regex("\\s+"), " ")
        .trim()

    /** "on beş dakika" -> "15 dakika", "yarım saat" -> "30 dakika" */
    fun digits(t: String): String {
        val words = t.replace("yarım saat", "30 dakika").split(' ')
        val out = ArrayList<String>(words.size)
        var i = 0
        while (i < words.size) {
            val w = words[i]
            val ten = tens[w]
            val one = ones[w]
            when {
                ten != null -> {
                    val next = words.getOrNull(i + 1)?.let { ones[it] }
                    out += (ten + (next ?: 0)).toString()
                    if (next != null) i++
                }
                one != null -> out += one.toString()
                else -> out += w
            }
            i++
        }
        return out.joinToString(" ")
    }

    private fun timer(t: String): Command? {
        if (listOf("zamanlayıcı", "sayaç", "geri sayım", "timer").none { it in t }) return null
        val d = digits(t)
        var seconds = 0
        Regex("(\\d+)\\s*(buçuk\\s*)?(saniye|sn|dakika|dk|saat)").findAll(d).forEach { m ->
            val n = m.groupValues[1].toInt()
            val unit = when (m.groupValues[3]) {
                "saniye", "sn" -> 1
                "dakika", "dk" -> 60
                else -> 3600
            }
            seconds += n * unit + if (m.groupValues[2].isNotEmpty()) unit / 2 else 0
        }
        return if (seconds in 1..86_400) Command.Timer(seconds) else null
    }

    private fun alarm(t: String): Command? {
        if ("alarm" !in t && "uyandır" !in t) return null
        if ("dakika" in t || "saniye" in t) return null // "10 dakika sonra" bir hatırlatıcıdır
        val d = digits(t)
        val m = Regex("(\\d{1,2})(?:[:.\\s](\\d{2}))?").find(d) ?: return null
        var hour = m.groupValues[1].toInt()
        var minute = m.groupValues[2].toIntOrNull() ?: 0
        if (m.groupValues[2].isEmpty() && "buçu" in d) minute = 30 // buçuk, buçuğa
        if (hour > 23 || minute > 59) return null
        val pm = "akşam" in t || "öğleden sonra" in t || ("gece" in t && hour >= 7)
        if (pm && hour in 1..11) hour += 12
        return Command.Alarm(hour, minute)
    }

    private fun torch(t: String): Command? {
        if ("fener" !in t && "flaş" !in t) return null
        return when {
            "kapat" in t || "söndür" in t -> Command.Torch(false)
            Regex("\\b(aç|yak)").containsMatchIn(t) -> Command.Torch(true)
            else -> null
        }
    }

    private fun battery(t: String): Command? =
        if ("telefon" in t && ("şarj" in t || "pil" in t)) Command.Battery else null

    /** "telefonun sesini kıs", "telefonu sessize al", "telefonun sesini yüzde 40 yap" */
    private fun phoneSound(t: String): Command? {
        // Telefon önce: "sesi kıs" telefonun sesidir; bilgisayarınki için "bilgisayarın sesini kıs" denir
        val phoneFirst = Regex("^(?:telefon(?:un|u|umun|umu)?|cep telefonu(?:nu|nun)?)(?:\\s|$)").containsMatchIn(t)
        val bareVolume = Regex("^(?:sesi|sesini|ses)\\s").containsMatchIn(t)
        if (!phoneFirst && !bareVolume) return null
        if (!phoneFirst && Regex("bilgisayar|\\bpc\\b|laptop").containsMatchIn(t)) return null
        return when {
            "titreşim" in t -> Command.Ringer(RingerMode.Vibrate)
            "sessizden çıkar" in t || "zil sesini aç" in t || "normal moda" in t -> Command.Ringer(RingerMode.Normal)
            "sessiz" in t -> Command.Ringer(RingerMode.Silent)
            "ses" !in t -> null
            else -> {
                val pct = Regex("(?:yüzde|%)\\s*(\\d{1,3})").find(digits(t))?.groupValues?.get(1)?.toInt()
                when {
                    pct != null && pct in 0..100 -> Command.Volume(0, pct)
                    "sonuna kadar" in t || "en yüksek" in t || "maksimum" in t -> Command.Volume(0, 100)
                    "yarıya" in t -> Command.Volume(0, 50)
                    "kıs" in t || "azalt" in t || "düşür" in t -> Command.Volume(-1)
                    "kapat" in t -> Command.Volume(0)
                    "aç" in t || "artır" in t || "yükselt" in t -> Command.Volume(1)
                    else -> null
                }
            }
        }
    }

    private val appPattern = Regex("^(?:telefon(?:da|dan|umda|umdan)|cep telefonunda)\\s+(.+?)\\s+(?:uygulamasını\\s+)?(?:aç|başlat)$")

    private fun openApp(t: String): Command? {
        val name = appPattern.find(t)?.groupValues?.get(1) ?: return null
        val clean = name.substringBefore('\'').removeSuffix(" uygulaması").trim()
        return if (clean.length >= 2) Command.OpenApp(clean) else null
    }

    private val navPattern = Regex("^(.+?)\\s+(?:için\\s+)?(?:yol tarifi|navigasyon(?:u)?|nasıl giderim)(?:\\s+\\S+)?$")

    private fun navigate(t: String): Command? {
        val raw = navPattern.find(t)?.groupValues?.get(1) ?: return null
        val place = if ('\'' in raw) {
            raw.substringBefore('\'')
        } else {
            // Yönelme eki: "eve" -> ev, "taksime" -> taksim, "kadıköye" -> kadıköy
            val vowels = "aeıioöuü"
            if (raw.length > 2 && raw.last() in "ea" && raw[raw.length - 2] !in vowels) raw.dropLast(1) else raw
        }
        return if (place.isNotBlank()) Command.Navigate(place.trim()) else null
    }

    private val callBlock = listOf("spotify", "youtube", "google", "internet", "web", "dosya", "bilgisayar", "klasör", "şarkı", "video", "haber")

    private val speakerWords = Regex("\\s*(?:hoparlörü açık|hoparlörden|hoparlörde|hoparlörle|hoparlör ile)\\s*")
    private val callBackPattern = Regex("^(?:beni\\s+)?son\\s+arayan(?:ı)?\\s+(?:geri\\s+)?ara$|^geri ara$|^son aramayı (?:tekrarla|geri ara)$")
    private val numberWords = listOf(" numarasını", " numarayı")

    private fun call(raw: String): Command? {
        val speaker = speakerWords.containsMatchIn(raw)
        val t = raw.replace(speakerWords, " ").replace(Regex("\\s+"), " ").trim()
        if (callBackPattern.matches(t)) return Command.CallBack(speaker)
        val m = Regex("^(.+?)\\s+(?:geri\\s+)?(?:ara|arar mısın|aramanı istiyorum)$").find(t) ?: return null
        var who = m.groupValues[1]
        numberWords.forEach { who = who.removeSuffix(it) }
        // "0532 123 45 67'yi ara", "112'yi ara"
        val digitsOnly = who.substringBefore('\'').replace(Regex("[\\s()-]"), "")
        if (Regex("^\\+?\\d{3,15}$").matches(digitsOnly)) return Command.CallNumber(digitsOnly, speaker)
        if (who.split(' ').size > 3 || callBlock.any { it in who }) return null
        if (Regex("'(?:da|de|ta|te)\\b").containsMatchIn(who)) return null // "Spotify'da ara" gibi
        if (who.any { it.isDigit() }) return null
        return Command.Call(who.substringBefore('\'').trim(), speaker)
    }

    /** Kişi adındaki ek: "annemi" -> annemi, annem; "ahmet'i" zaten ayrıldı. */
    fun nameStems(name: String): List<String> {
        val out = linkedSetOf(name)
        // Belirtme ("annemi") ve yönelme ("anneme", "ahmet'e" -> mesaj ve WhatsApp'ta) ekleri
        for (suffix in listOf("yi", "yı", "yu", "yü", "ni", "nı", "nu", "nü", "ye", "ya", "i", "ı", "u", "ü", "e", "a")) {
            if (name.length > suffix.length + 2 && name.endsWith(suffix)) out += name.dropLast(suffix.length)
        }
        return out.toList()
    }
}
