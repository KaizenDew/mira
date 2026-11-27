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
import android.provider.ContactsContract
import java.util.Locale

/** CommandParser'ın bulduğu komutu telefonda çalıştırır ve kısa bir cevap döner. */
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
            is Command.Call -> call(command.name)
            is Command.Volume -> volume(command.step, command.percent)
            is Command.Ringer -> ringer(command.mode)
        }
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

    private fun call(name: String): String? {
        val shortPhrase = name.split(' ').size <= 2
        if (context.checkSelfPermission(Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) {
            // "X'i ara" arama da olabilir: izin yokken yalnızca kısa cümleleri sahiplen
            return if (shortPhrase) "Kişilerini arayabilmem için Mira ayarlarından Kişiler iznini ver." else null
        }
        val contact = CommandParser.nameStems(name.lowercase(tr)).firstNotNullOfOrNull(::findContact) ?: return null
        val number = Uri.parse("tel:" + Uri.encode(contact.second))
        val canCall = context.checkSelfPermission(Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED
        val ok = launch(Intent(if (canCall) Intent.ACTION_CALL else Intent.ACTION_DIAL, number))
        return when {
            !ok -> "Arama yapılamadı."
            canCall -> "${contact.first} aranıyor."
            else -> "${contact.first} için numara hazır, aramak için dokun."
        }
    }

    private fun findContact(stem: String): Pair<String, String>? {
        if (stem.length < 2) return null
        val uri = Uri.withAppendedPath(ContactsContract.CommonDataKinds.Phone.CONTENT_FILTER_URI, Uri.encode(stem))
        val projection = arrayOf(
            ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
            ContactsContract.CommonDataKinds.Phone.NUMBER,
        )
        return runCatching {
            context.contentResolver.query(uri, projection, null, null, null)?.use { c ->
                if (c.moveToFirst()) c.getString(0) to c.getString(1) else null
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
