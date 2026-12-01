package com.mira.assistant.device

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraManager
import android.app.NotificationManager
import android.media.AudioManager
import android.provider.Settings
import android.net.Uri
import android.os.BatteryManager
import android.provider.AlarmClock
import android.os.Bundle
import android.provider.CalendarContract
import android.provider.CallLog
import android.content.ContentUris
import android.provider.ContactsContract
import android.telecom.TelecomManager
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.os.StatFs
import android.provider.MediaStore
import android.view.KeyEvent
import java.util.Locale

/** CommandParser'ın bulduğu komutu telefonda çalıştırır ve kısa bir cevap döner. */
// Ses kademeleri yüzdeye tam oturmaz (15 kademede %40 -> %43); bundan büyük fark "ayarlanamadı" sayılır
private const val VOLUME_TOLERANCE = 8

class DeviceActions(private val context: Context) {
    private val tr = Locale("tr", "TR")

    /** null: telefon komutu değil, cümle bilgisayardaki Mira'ya gider. */
    fun tryHandle(text: String): String? {
        val command = CommandParser.parse(text) ?: return null
        return when (command) {
            is Command.Timer -> timer(command.seconds)
            is Command.Alarm -> alarm(command.hour, command.minute)
            is Command.Torch -> torch(command.on)
            Command.Battery -> battery()
            is Command.OpenApp -> openApp(command.name)
            is Command.Navigate -> navigate(command.place)
            is Command.Call -> call(command.name, command.speaker)
            is Command.CallNumber -> dial(spaced(command.number), command.number, command.speaker)
            is Command.CallBack -> callBack(command.speaker)
            is Command.Volume -> volume(command.step, command.percent)
            is Command.Ringer -> ringer(command.mode)
        }
    }

    /**
     * Sunucudan gelen `phone_control` komutu (canlı sohbet, bilgisayardan istek ya da kalıba uymayan cümle).
     * (başarılı mı, kullanıcıya söylenecek kısa metin). Eylem adları mira/phone_control.py ACTIONS ile aynıdır.
     */
    fun control(action: String, value: String): Pair<Boolean, String> = when (action) {
        "volume_get" -> volumeNow()?.let { true to "Telefonun sesi %$it." } ?: (false to "Ses ayarına ulaşılamadı.")
        "volume_up" -> true to volume(1, null)
        "volume_down" -> true to volume(-1, null)
        "mute" -> true to volume(0, null)
        "volume_set" -> percent(value)?.let(::volumeSet) ?: (false to "Ses için 0-100 arası bir değer gerekli.")
        "ringer_silent" -> true to ringer(RingerMode.Silent)
        "ringer_vibrate" -> true to ringer(RingerMode.Vibrate)
        "ringer_normal" -> true to ringer(RingerMode.Normal)
        "dnd_on" -> doNotDisturb(true)
        "dnd_off" -> doNotDisturb(false)
        "media_play_pause" -> mediaKey(KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, "Oynat/duraklat gönderildi.")
        "media_next" -> mediaKey(KeyEvent.KEYCODE_MEDIA_NEXT, "Sonraki parçaya geçildi.")
        "media_previous" -> mediaKey(KeyEvent.KEYCODE_MEDIA_PREVIOUS, "Önceki parçaya geçildi.")
        "media_stop" -> mediaKey(KeyEvent.KEYCODE_MEDIA_PAUSE, "Müzik durduruldu.")
        "brightness_set" -> percent(value)?.let(::brightness) ?: (false to "Parlaklık için 0-100 arası bir değer gerekli.")
        "brightness_auto" -> systemSetting { Settings.System.putInt(it, Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC); "Otomatik parlaklık açıldı." }
        "screen_timeout" -> value.toIntOrNull()?.takeIf { it in 15..1800 }?.let { s ->
            systemSetting { Settings.System.putInt(it, Settings.System.SCREEN_OFF_TIMEOUT, s * 1000); "Ekran ${duration(s).removeSuffix("lik").removeSuffix("lık")} sonra kapanacak." }
        } ?: (false to "Ekran kapanma süresi 15 saniye ile 30 dakika arasında olmalı.")
        "torch_on" -> torch(true).let { (it == "Fener açıldı.") to it }
        "torch_off" -> torch(false).let { (it == "Fener kapatıldı.") to it }
        "battery" -> battery().let { !it.startsWith("Pil bilgisi") to it }
        "status" -> true to status()
        "find_phone" -> findPhone()
        "open_settings" -> openSettings(value)
        "camera_photo" -> opened(Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA), "Kamera açıldı.", "Kamera uygulaması bulunamadı.")
        "camera_selfie" -> opened(
            Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)
                // Ön kamera için resmi bir ek yok; yaygın kamera uygulamalarının tanıdığı ekler
                .putExtra("android.intent.extras.CAMERA_FACING", 1)
                .putExtra("android.intent.extras.LENS_FACING_FRONT", 1)
                .putExtra("android.intent.extra.USE_FRONT_CAMERA", true),
            "Ön kamera açıldı.",
            "Kamera uygulaması bulunamadı.",
        )
        "camera_video" -> opened(Intent(MediaStore.INTENT_ACTION_VIDEO_CAMERA), "Video kamerası açıldı.", "Kamera uygulaması bulunamadı.")
        "timer" -> value.toIntOrNull()?.takeIf { it in 1..86_400 }?.let { s -> timer(s).let { it.endsWith("kuruldu.") to it } }
            ?: (false to "Zamanlayıcı süresi geçersiz.")
        "alarm" -> Regex("^(\\d{1,2})[:.](\\d{2})$").find(value.trim())?.let { m ->
            val h = m.groupValues[1].toInt()
            val min = m.groupValues[2].toInt()
            if (h > 23 || min > 59) null else alarm(h, min).let { it.endsWith("kuruldu.") to it }
        } ?: (false to "Alarm saati geçersiz.")
        "show_alarms" -> opened(Intent(AlarmClock.ACTION_SHOW_ALARMS), "Alarmlar açıldı.", "Saat uygulaması bulunamadı.")
        "show_timers" -> opened(Intent(AlarmClock.ACTION_SHOW_TIMERS), "Zamanlayıcılar açıldı.", "Saat uygulaması bulunamadı.")
        "dismiss_alarm" -> opened(
            Intent(AlarmClock.ACTION_DISMISS_ALARM).putExtra(AlarmClock.EXTRA_ALARM_SEARCH_MODE, AlarmClock.ALARM_SEARCH_MODE_NEXT),
            "Sıradaki alarm kapatıldı.",
            "Saat uygulaması alarm kapatmayı desteklemiyor.",
        )
        "snooze_alarm" -> opened(Intent(AlarmClock.ACTION_SNOOZE_ALARM), "Alarm ertelendi.", "Çalan bir alarm yok ya da saat uygulaması desteklemiyor.")
        "call" -> callTarget(value)
        "call_back" -> callBack(false).let { (it.endsWith("aranıyor.") || it.endsWith("dokun.")) to it }
        "sms" -> message(value, whatsapp = false)
        "whatsapp" -> message(value, whatsapp = true)
        "navigate" -> navigate(value).let { it.endsWith("açılıyor.") to it }
        "open_app" -> openApp(value).let { it.endsWith("açılıyor.") to it }
        else -> false to "Bu telefon komutunu tanımıyorum: $action"
    }

    private fun percent(value: String): Int? = value.trim().removeSuffix("%").toDoubleOrNull()?.toInt()?.takeIf { it in 0..100 }

    private fun opened(intent: Intent, ok: String, fail: String): Pair<Boolean, String> =
        if (launch(intent)) true to ok else false to fail

    private fun volumeNow(): Int? {
        val am = context.getSystemService(AudioManager::class.java) ?: return null
        val stream = AudioManager.STREAM_MUSIC
        return am.getStreamVolume(stream) * 100 / am.getStreamMaxVolume(stream).coerceAtLeast(1)
    }

    private fun mediaKey(code: Int, done: String): Pair<Boolean, String> {
        val am = context.getSystemService(AudioManager::class.java) ?: return false to "Ses ayarına ulaşılamadı."
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, code))
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, code))
        return true to done
    }

    private fun doNotDisturb(on: Boolean): Pair<Boolean, String> {
        val nm = context.getSystemService(NotificationManager::class.java) ?: return false to "Bildirim ayarına ulaşılamadı."
        if (!nm.isNotificationPolicyAccessGranted) {
            launch(Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS))
            return false to "Rahatsız Etmeyin için açılan ekranda Mira'ya izin ver, sonra tekrar söyle."
        }
        nm.setInterruptionFilter(if (on) NotificationManager.INTERRUPTION_FILTER_PRIORITY else NotificationManager.INTERRUPTION_FILTER_ALL)
        return true to if (on) "Rahatsız Etmeyin açıldı." else "Rahatsız Etmeyin kapatıldı."
    }

    /** Parlaklık ve ekran süresi gibi sistem ayarları: "sistem ayarlarını değiştirme" izni gerekir. */
    private fun systemSetting(write: (android.content.ContentResolver) -> String): Pair<Boolean, String> {
        if (!Settings.System.canWrite(context)) {
            launch(Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:${context.packageName}")))
            return false to "Bunu yapabilmem için açılan ekranda Mira'ya 'sistem ayarlarını değiştirme' izni ver."
        }
        return runCatching { true to write(context.contentResolver) }
            .getOrElse { false to "Ayar değiştirilemedi: ${it.message}" }
    }

    private fun brightness(percent: Int): Pair<Boolean, String> = systemSetting { resolver ->
        Settings.System.putInt(resolver, Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL)
        Settings.System.putInt(resolver, Settings.System.SCREEN_BRIGHTNESS, (percent * 255 + 50) / 100)
        "Ekran parlaklığı %$percent."
    }

    private fun status(): String {
        val parts = mutableListOf(battery().removeSuffix("."))
        volumeNow()?.let { parts += "medya sesi %$it" }
        context.getSystemService(AudioManager::class.java)?.let { am ->
            parts += when (am.ringerMode) {
                AudioManager.RINGER_MODE_SILENT -> "zil sessiz"
                AudioManager.RINGER_MODE_VIBRATE -> "zil titreşimde"
                else -> "zil açık"
            }
        }
        context.getSystemService(ConnectivityManager::class.java)?.let { cm ->
            val caps = cm.getNetworkCapabilities(cm.activeNetwork)
            parts += when {
                caps == null -> "internet yok"
                caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "Wi-Fi'a bağlı"
                caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "mobil veride"
                else -> "internete bağlı"
            }
        }
        val stat = StatFs(Environment.getDataDirectory().path)
        parts += "boş alan ${stat.availableBytes / 1_000_000_000} GB"
        return parts.joinToString(", ") + "."
    }

    /** "Telefonum nerede?": sessizde bile alarm sesiyle 20 saniye çalar. */
    private fun findPhone(): Pair<Boolean, String> {
        val am = context.getSystemService(AudioManager::class.java) ?: return false to "Ses ayarına ulaşılamadı."
        val uri = RingtoneManager.getActualDefaultRingtoneUri(context, RingtoneManager.TYPE_ALARM)
            ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
        val tone = RingtoneManager.getRingtone(context, uri) ?: return false to "Çalacak bir ses bulunamadı."
        val before = am.getStreamVolume(AudioManager.STREAM_ALARM)
        am.setStreamVolume(AudioManager.STREAM_ALARM, am.getStreamMaxVolume(AudioManager.STREAM_ALARM), 0)
        tone.audioAttributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).build()
        tone.play()
        Handler(Looper.getMainLooper()).postDelayed({
            tone.stop()
            am.setStreamVolume(AudioManager.STREAM_ALARM, before, 0)
        }, 20_000)
        return true to "Telefon 20 saniye boyunca yüksek sesle çalıyor."
    }

    private fun openSettings(page: String): Pair<Boolean, String> {
        val (action, label) = when (page) {
            "wifi" -> Settings.Panel.ACTION_WIFI to "Wi-Fi"
            "internet", "mobile_data" -> Settings.Panel.ACTION_INTERNET_CONNECTIVITY to "İnternet"
            "nfc" -> Settings.Panel.ACTION_NFC to "NFC"
            "bluetooth" -> Settings.ACTION_BLUETOOTH_SETTINGS to "Bluetooth"
            "hotspot" -> "android.settings.TETHER_SETTINGS" to "Erişim noktası"
            "airplane" -> Settings.ACTION_AIRPLANE_MODE_SETTINGS to "Uçak modu"
            "location" -> Settings.ACTION_LOCATION_SOURCE_SETTINGS to "Konum"
            "display" -> Settings.ACTION_DISPLAY_SETTINGS to "Ekran"
            "sound" -> Settings.ACTION_SOUND_SETTINGS to "Ses"
            "battery" -> Intent.ACTION_POWER_USAGE_SUMMARY to "Pil"
            "notifications" -> "android.settings.NOTIFICATION_SETTINGS" to "Bildirim"
            "apps" -> Settings.ACTION_APPLICATION_SETTINGS to "Uygulama"
            "storage" -> Settings.ACTION_INTERNAL_STORAGE_SETTINGS to "Depolama"
            else -> Settings.ACTION_SETTINGS to "Ayarlar"
        }
        if (launch(Intent(action))) return true to "$label ayarları açıldı."
        // Üretici ekranı yoksa (ör. erişim noktası) kablosuz ayarlarına, o da yoksa ana ayarlara düş
        if (launch(Intent(Settings.ACTION_WIRELESS_SETTINGS)) || launch(Intent(Settings.ACTION_SETTINGS))) {
            return true to "$label ekranı bu telefonda doğrudan açılamadı; ayarlar açıldı."
        }
        return false to "Ayarlar açılamadı."
    }

    private fun callTarget(target: String): Pair<Boolean, String> {
        val digitsOnly = target.replace(Regex("[\\s()-]"), "")
        if (Regex("^\\+?\\d{3,15}$").matches(digitsOnly)) {
            return dial(spaced(digitsOnly), digitsOnly, false).let { (it != "Arama yapılamadı.") to it }
        }
        val said = call(target.substringBefore('\'').lowercase(tr), false) ?: return false to "Rehberde \"$target\" adında birini bulamadım."
        return (said.endsWith("aranıyor.") || said.endsWith("dokun.")) to said
    }

    /** "kişi|mesaj": mesaj yazılmış olarak açılır, GÖNDER'e kullanıcı basar. */
    private fun message(value: String, whatsapp: Boolean): Pair<Boolean, String> {
        val who = value.substringBefore('|').trim().substringBefore('\'') // "Ahmet'e" -> Ahmet
        val body = value.substringAfter('|', "").trim()
        val digitsOnly = who.replace(Regex("[\\s()-]"), "")
        val contact = if (Regex("^\\+?\\d{3,15}$").matches(digitsOnly)) {
            spaced(digitsOnly) to digitsOnly
        } else {
            if (!granted(Manifest.permission.READ_CONTACTS)) return false to "Kişilerini bulabilmem için Mira ayarlarından Kişiler iznini ver."
            CommandParser.nameStems(who.lowercase(tr)).firstNotNullOfOrNull(::findContact)
                ?: return false to "Rehberde \"$who\" adında birini bulamadım."
        }
        val (label, number) = contact
        if (whatsapp) {
            var intl = number.filter(Char::isDigit)
            if (intl.length == 11 && intl.startsWith("0")) intl = "9$intl" // 05xx -> 905xx
            if (intl.length == 10 && intl.startsWith("5")) intl = "90$intl"
            val uri = Uri.parse("https://wa.me/$intl?text=${Uri.encode(body)}")
            return if (launch(preferred(Intent(Intent.ACTION_VIEW, uri), listOf("com.whatsapp", "com.whatsapp.w4b")))) {
                true to "WhatsApp'ta $label için mesaj hazır, göndermek için dokun."
            } else {
                false to "WhatsApp bulunamadı."
            }
        }
        val sms = Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:$number")).putExtra("sms_body", body)
        return if (launch(sms)) true to "$label için SMS hazır, göndermek için dokun." else false to "Mesaj uygulaması bulunamadı."
    }

    private fun timer(seconds: Int): String {
        val ok = launch(
            Intent(AlarmClock.ACTION_SET_TIMER)
                .putExtra(AlarmClock.EXTRA_LENGTH, seconds)
                .putExtra(AlarmClock.EXTRA_MESSAGE, "Mira")
                .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
        )
        return if (ok) "${duration(seconds)} zamanlayıcı kuruldu." else "Saat uygulaması bulunamadı."
    }

    private fun alarm(hour: Int, minute: Int): String {
        val ok = launch(
            Intent(AlarmClock.ACTION_SET_ALARM)
                .putExtra(AlarmClock.EXTRA_HOUR, hour)
                .putExtra(AlarmClock.EXTRA_MINUTES, minute)
                .putExtra(AlarmClock.EXTRA_MESSAGE, "Mira")
                .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
        )
        return if (ok) "Alarm %02d:%02d için kuruldu.".format(hour, minute) else "Saat uygulaması bulunamadı."
    }

    private fun torch(on: Boolean): String {
        val cm = context.getSystemService(CameraManager::class.java) ?: return "Bu telefonda fener yok."
        val id = cm.cameraIdList.firstOrNull {
            cm.getCameraCharacteristics(it).get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true
        } ?: return "Bu telefonda fener yok."
        return try {
            cm.setTorchMode(id, on)
            if (on) "Fener açıldı." else "Fener kapatıldı."
        } catch (e: Exception) {
            "Fener şu an kullanılamıyor (kamera açık olabilir)."
        }
    }

    private fun volume(step: Int, percent: Int?): String {
        val am = context.getSystemService(AudioManager::class.java) ?: return "Ses ayarına ulaşılamadı."
        val stream = AudioManager.STREAM_MUSIC
        val max = am.getStreamMaxVolume(stream)
        when {
            percent != null -> am.setStreamVolume(stream, (max * percent + 50) / 100, AudioManager.FLAG_SHOW_UI)
            step == 0 -> am.adjustStreamVolume(stream, AudioManager.ADJUST_MUTE, AudioManager.FLAG_SHOW_UI)
            else -> {
                if (step > 0) am.adjustStreamVolume(stream, AudioManager.ADJUST_UNMUTE, 0)
                val dir = if (step > 0) AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER
                repeat(3) { am.adjustStreamVolume(stream, dir, if (it == 2) AudioManager.FLAG_SHOW_UI else 0) }
            }
        }
        if (step == 0 && percent == null) return "Telefonun sesi kapatıldı."
        val now = am.getStreamVolume(stream) * 100 / max.coerceAtLeast(1)
        return "Telefonun sesi %$now."
    }

    /**
     * Sesi ayarlar ve gerçekten o seviyeye geldi mi bakar. Android "işitme koruması" yüksek medya sesini
     * kullanıcı onaylamadan açmaz; eskiden bu durumda da başarılı deniyordu (2026-12-01: %80 istendi, %43'te kaldı).
     */
    private fun volumeSet(percent: Int): Pair<Boolean, String> {
        val result = volume(0, percent)
        val now = volumeNow() ?: return false to result
        return if (percent - now > VOLUME_TOLERANCE) {
            false to "Telefonun sesi %$now'da kaldı: Android yüksek sesi onaysız açmıyor (işitme koruması). " +
                "Telefonda çıkan uyarıyı onayla ya da sesi tuşla aç."
        } else {
            true to result
        }
    }

    private fun ringer(mode: RingerMode): String {
        val am = context.getSystemService(AudioManager::class.java) ?: return "Ses ayarına ulaşılamadı."
        val nm = context.getSystemService(NotificationManager::class.java)
        if (mode == RingerMode.Silent && nm?.isNotificationPolicyAccessGranted != true) {
            // Tam sessiz için Android "Rahatsız Etmeyin" erişimi ister; olmadan titreşime alınır
            am.ringerMode = AudioManager.RINGER_MODE_VIBRATE
            launch(Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS))
            return "Titreşime aldım. Tam sessiz için açılan ekranda Mira'ya izin ver."
        }
        return try {
            am.ringerMode = when (mode) {
                RingerMode.Silent -> AudioManager.RINGER_MODE_SILENT
                RingerMode.Vibrate -> AudioManager.RINGER_MODE_VIBRATE
                RingerMode.Normal -> AudioManager.RINGER_MODE_NORMAL
            }
            when (mode) {
                RingerMode.Silent -> "Telefon sessize alındı."
                RingerMode.Vibrate -> "Telefon titreşime alındı."
                RingerMode.Normal -> "Telefonun zil sesi açıldı."
            }
        } catch (e: SecurityException) {
            "Zil modunu değiştirmek için izin gerekli."
        }
    }

    private fun battery(): String {
        val bm = context.getSystemService(BatteryManager::class.java) ?: return "Pil bilgisi okunamadı."
        val level = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        return if (bm.isCharging) "Telefonun şarjı %$level, şarj oluyor." else "Telefonun şarjı %$level."
    }

    /** Sunucu telefonda bir uygulama açılmasını istedi. null: açıldı; değilse kullanıcıya gösterilecek not. */
    fun openAppRequested(name: String): String? = openApp(name).takeUnless { it.endsWith("açılıyor.") }

    /** Adlar sırayla denenir (ör. "Tasks", "Görevler"); biri açılınca durur. true: açıldı. */
    fun openFirstApp(names: List<String>): Boolean = names.any { openAppRequested(it) == null }

    /** Telefonun takvim uygulamasını (Google Takvim, MIUI Takvim...) o tarihte açar. "2026-11-23" */
    fun openCalendar(isoDate: String): String? {
        val day = runCatching { java.time.LocalDate.parse(isoDate.take(10)) }.getOrNull() ?: java.time.LocalDate.now()
        val millis = day.atTime(8, 0).atZone(java.time.ZoneId.systemDefault()).toInstant().toEpochMilli()
        val uri = CalendarContract.CONTENT_URI.buildUpon().appendPath("time").let { ContentUris.appendId(it, millis) }.build()
        // "time/epoch" türü olmadan bu adresi Mesajlar, Notlar gibi ilgisiz uygulamalar da sahipleniyor
        val intent = preferred(
            Intent(Intent.ACTION_VIEW).setDataAndType(uri, "time/epoch"),
            listOf("com.google.android.calendar", "com.xiaomi.calendar", "com.android.calendar"),
        )
        if (launch(intent)) return null
        // Takvim uygulaması bu türü tanımıyorsa en azından uygulamayı aç
        return if (openFirstApp(listOf("Takvim", "Calendar", "Google Takvim"))) null else "Telefonda takvim uygulaması bulunamadı."
    }

    /** Sunucu telefonda bir adres açılmasını istedi (Spotify, YouTube, web). null: açıldı. */
    fun openUri(raw: String): String? {
        val uri = runCatching { Uri.parse(raw.trim()) }.getOrNull() ?: return "Adres açılamadı."
        if (uri.scheme !in setOf("http", "https", "spotify")) return "Bu adres telefonda açılamaz."
        // Gmail bağlantıyla açılınca bazı sürümlerde çöküyor: uygulamayı simgesinden açar gibi aç
        if (uri.host == "mail.google.com") {
            context.packageManager.getLaunchIntentForPackage("com.google.android.gm")?.let { if (launch(it)) return null }
        }
        if (launch(preferred(Intent(Intent.ACTION_VIEW, uri), appFor(uri)))) return null
        return if (uri.scheme == "spotify") "Telefonda Spotify yüklü değil." else "Adresi açacak bir uygulama bulunamadı."
    }

    /** Adresi açabilecek birkaç uygulama varken "Şununla aç" sorusu çıkmasın: bilinen uygulamayı seç. */
    private fun appFor(uri: Uri): List<String> = when {
        uri.scheme == "spotify" || uri.host?.endsWith("spotify.com") == true -> listOf("com.spotify.music")
        uri.host?.endsWith("youtube.com") == true || uri.host == "youtu.be" -> listOf("com.google.android.youtube")
        uri.host == "calendar.google.com" -> listOf("com.google.android.calendar")
        uri.host == "drive.google.com" || uri.host == "docs.google.com" -> listOf("com.google.android.apps.docs")
        else -> emptyList()
    }

    /** İlk yüklü ve bu adresi açabilen uygulamaya yönlendirir; hiçbiri yoksa sistem seçsin. */
    private fun preferred(intent: Intent, packages: List<String>): Intent {
        val pm = context.packageManager
        val pkg = packages.firstOrNull { pkg -> Intent(intent).setPackage(pkg).resolveActivity(pm) != null }
        return if (pkg != null) intent.setPackage(pkg) else intent
    }

    private fun openApp(name: String): String {
        val pm = context.packageManager
        val launcher = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val apps = pm.queryIntentActivities(launcher, 0)
            .map { it.loadLabel(pm).toString() to it.activityInfo.packageName }
        val wanted = name.lowercase(tr)
        val stems = listOf(wanted) + CommandParser.nameStems(wanted).drop(1)
        val match = apps.firstOrNull { (label, _) -> label.lowercase(tr) in stems }
            ?: apps.firstOrNull { (label, _) -> stems.any { it.length >= 3 && label.lowercase(tr).startsWith(it) } }
            ?: apps.firstOrNull { (label, _) -> stems.any { it.length >= 4 && it in label.lowercase(tr) } }
            ?: return "Telefonda \"$name\" adında bir uygulama bulamadım."
        val intent = pm.getLaunchIntentForPackage(match.second) ?: return "${match.first} açılamadı."
        return if (launch(intent)) "${match.first} açılıyor." else "${match.first} açılamadı."
    }

    private fun navigate(place: String): String {
        val q = Uri.encode(place)
        val ok = launch(Intent(Intent.ACTION_VIEW, Uri.parse("google.navigation:q=$q"))) ||
            launch(Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=$q")))
        val title = place.replaceFirstChar { it.titlecase(tr) }
        return if (ok) "$title için yol tarifi açılıyor." else "Harita uygulaması bulunamadı."
    }

    private fun call(name: String, speaker: Boolean): String? {
        val shortPhrase = name.split(' ').size <= 2
        if (!granted(Manifest.permission.READ_CONTACTS)) {
            // "X'i ara" arama da olabilir: izin yokken yalnızca kısa cümleleri sahiplen
            return if (shortPhrase) "Kişilerini arayabilmem için Mira ayarlarından Kişiler iznini ver." else null
        }
        val contact = CommandParser.nameStems(name.lowercase(tr)).firstNotNullOfOrNull(::findContact) ?: return null
        return dial(contact.first, contact.second, speaker)
    }

    private fun callBack(speaker: Boolean): String {
        if (!granted(Manifest.permission.READ_CALL_LOG)) {
            return "Son arayanı bulabilmem için Mira ayarlarından Arama kaydı iznini ver."
        }
        val last = runCatching {
            context.contentResolver.query(
                CallLog.Calls.CONTENT_URI,
                arrayOf(CallLog.Calls.NUMBER, CallLog.Calls.CACHED_NAME),
                "${CallLog.Calls.TYPE} IN (?, ?, ?)",
                arrayOf(CallLog.Calls.INCOMING_TYPE, CallLog.Calls.MISSED_TYPE, CallLog.Calls.REJECTED_TYPE).map(Int::toString).toTypedArray(),
                "${CallLog.Calls.DATE} DESC",
            )?.use { c -> if (c.moveToFirst()) c.getString(0) to c.getString(1) else null }
        }.getOrNull()
        val number = last?.first?.takeIf { it.isNotBlank() } ?: return "Geri aranacak bir arama bulamadım (numara gizli olabilir)."
        return dial(last.second?.takeIf { it.isNotBlank() } ?: spaced(number), number, speaker)
    }

    /** CALL_PHONE izni varsa doğrudan arar, yoksa numarayı tuşlanmış olarak açar. */
    private fun dial(label: String, number: String, speaker: Boolean): String {
        val uri = Uri.fromParts("tel", number, null)
        if (granted(Manifest.permission.CALL_PHONE)) {
            val extras = Bundle()
            if (speaker) extras.putBoolean(TelecomManager.EXTRA_START_CALL_WITH_SPEAKERPHONE, true)
            val placed = runCatching { context.getSystemService(TelecomManager::class.java).placeCall(uri, extras) }.isSuccess
            if (placed) return if (speaker) "$label hoparlörden aranıyor." else "$label aranıyor."
        }
        return if (launch(Intent(Intent.ACTION_DIAL, uri))) "$label için numara hazır, aramak için dokun." else "Arama yapılamadı."
    }

    private fun granted(permission: String) = context.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED

    /** 05321234567 -> 0532 123 45 67 (okunurken anlaşılsın) */
    private fun spaced(n: String): String =
        if (n.length == 11 && n.startsWith("0")) "${n.substring(0, 4)} ${n.substring(4, 7)} ${n.substring(7, 9)} ${n.substring(9)}" else n

    /** Aynı ada birden çok numara varsa: tam ad eşleşmesi, varsayılan numara, cep telefonu öne. */
    private fun findContact(stem: String): Pair<String, String>? {
        if (stem.length < 2) return null
        val uri = Uri.withAppendedPath(ContactsContract.CommonDataKinds.Phone.CONTENT_FILTER_URI, Uri.encode(stem))
        val projection = arrayOf(
            ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
            ContactsContract.CommonDataKinds.Phone.NUMBER,
            ContactsContract.CommonDataKinds.Phone.IS_SUPER_PRIMARY,
            ContactsContract.CommonDataKinds.Phone.TYPE,
        )
        return runCatching {
            context.contentResolver.query(uri, projection, null, null, null)?.use { c ->
                var best: Pair<String, String>? = null
                var bestScore = -1
                while (c.moveToNext()) {
                    val name = c.getString(0) ?: continue
                    val number = c.getString(1) ?: continue
                    val lower = name.lowercase(tr)
                    var score = 0
                    if (lower == stem || stem in lower.split(' ')) score += 4
                    if (c.getInt(2) != 0) score += 2
                    if (c.getInt(3) == ContactsContract.CommonDataKinds.Phone.TYPE_MOBILE) score += 1
                    if (score > bestScore) {
                        best = name to number
                        bestScore = score
                    }
                }
                best
            }
        }.getOrNull()
    }

    private fun launch(intent: Intent): Boolean = try {
        context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        true
    } catch (e: ActivityNotFoundException) {
        false
    } catch (e: SecurityException) {
        false
    }

    private fun duration(seconds: Int): String {
        val h = seconds / 3600
        val m = seconds % 3600 / 60
        val s = seconds % 60
        // Son birime ünlü uyumuna göre ek: saatlik, dakikalık, saniyelik
        return listOfNotNull(
            if (h > 0) "$h saat" else null,
            if (m > 0) "$m dakika" else null,
            if (s > 0) "$s saniye" else null,
        ).joinToString(" ") + if (s > 0 || (m == 0 && h > 0)) "lik" else "lık"
    }
}
