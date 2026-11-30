package com.mira.assistant.core

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.provider.Settings
import com.mira.assistant.BuildConfig
import com.mira.assistant.net.MiraApi
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest

/** Bilgisayarda hazır bekleyen yeni sürüm. */
data class AppUpdate(
    val versionCode: Int,
    val versionName: String,
    val size: Long,
    val sha256: String,
    val builtAt: String,
)

/** Güncellemenin durumu: telefon ekranında şerit olarak görünür. */
sealed interface UpdateState {
    data object None : UpdateState
    data class Ready(val update: AppUpdate) : UpdateState
    data class Downloading(val update: AppUpdate, val progress: Float) : UpdateState
    data class Installing(val update: AppUpdate) : UpdateState
    data class NeedsPermission(val update: AppUpdate) : UpdateState
    data class Failed(val update: AppUpdate, val message: String) : UpdateState
}

/**
 * Uygulama içi güncelleme: bilgisayardaki Mira son derlenen APK'yı sunar, telefon indirip
 * Android'in kendi kurucusuyla üzerine kurar. Aynı imza ve daha büyük sürüm kodu sayesinde
 * uygulama silinmez, veriler ve eşleştirme yerinde kalır.
 */
class Updater(private val context: Context, private val api: MiraApi) {

    /** Sunucudaki sürüm bu telefondakinden yeniyse onu döner. */
    suspend fun check(): AppUpdate? {
        val info = api.latestApp()
        return parse(info, BuildConfig.VERSION_CODE, context.packageName)
    }

    fun canInstall(): Boolean = context.packageManager.canRequestPackageInstalls()

    /** "Bilinmeyen uygulamaları yükle" iznini Mira için açan ayar ekranı. */
    fun permissionIntent(): Intent =
        Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    /** APK'yı indirir, özetini doğrular ve kurulumu başlatır (Android onay penceresini gösterir). */
    suspend fun downloadAndInstall(update: AppUpdate, onProgress: (Float) -> Unit) {
        val dir = File(context.cacheDir, "updates").apply { mkdirs() }
        dir.listFiles()?.forEach { it.delete() } // önceki yarım indirmeler
        val apk = File(dir, "mira-${update.versionCode}.apk")
        api.downloadApk(apk, update.size, onProgress)
        val actual = withContext(Dispatchers.IO) { sha256(apk) }
        if (!actual.equals(update.sha256, ignoreCase = true)) {
            apk.delete()
            throw IllegalStateException("İndirilen dosya bozuk geldi, yeniden dene.")
        }
        withContext(Dispatchers.IO) { install(apk) }
    }

    private fun install(apk: File) {
        val installer = context.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(context.packageName)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
            }
        }
        val id = installer.createSession(params)
        installer.openSession(id).use { session ->
            session.openWrite("mira.apk", 0, apk.length()).use { out ->
                apk.inputStream().use { it.copyTo(out) }
                session.fsync(out)
            }
            val intent = Intent(context, InstallResultReceiver::class.java)
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or
                (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0)
            val pending = PendingIntent.getBroadcast(context, id, intent, flags)
            session.commit(pending.intentSender)
        }
        apk.delete()
    }

    companion object {
        fun parse(info: JSONObject, currentCode: Int, packageName: String): AppUpdate? {
            if (!info.optBoolean("available", false)) return null
            val pkg = info.optString("package")
            if (pkg.isNotEmpty() && pkg != packageName) return null
            val code = info.optInt("version_code", 0)
            val sha = info.optString("sha256")
            if (code <= currentCode || sha.length != 64) return null
            return AppUpdate(
                versionCode = code,
                versionName = info.optString("version_name"),
                size = info.optLong("size", 0L),
                sha256 = sha,
                builtAt = info.optString("built_at"),
            )
        }

        /** "2026-11-29T14:05" → "29.11 14:05" */
        fun shortTime(iso: String): String {
            val m = Regex("""\d{4}-(\d{2})-(\d{2})T(\d{2}:\d{2})""").find(iso) ?: return ""
            val (month, day, time) = m.destructured
            return "$day.$month $time"
        }

        fun sha256(file: File): String {
            val digest = MessageDigest.getInstance("SHA-256")
            file.inputStream().use { input ->
                val buf = ByteArray(1 shl 16)
                while (true) {
                    val n = input.read(buf)
                    if (n < 0) break
                    digest.update(buf, 0, n)
                }
            }
            return digest.digest().joinToString("") { "%02x".format(it) }
        }
    }
}

/** Kurucunun sonucu: kullanıcı onayı gerekiyorsa Android'in onay penceresini açar. */
class InstallResultReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = if (Build.VERSION.SDK_INT >= 33) {
                    intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                } else {
                    intent.getParcelableExtra(Intent.EXTRA_INTENT)
                }
                confirm?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)?.let { runCatching { context.startActivity(it) } }
            }
            PackageInstaller.STATUS_SUCCESS -> Unit // yeni sürüm açılır (MY_PACKAGE_REPLACED)
            else -> {
                val message = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE).orEmpty()
                InstallEvents.failed(message)
            }
        }
    }
}

/** Kurucu hatasını ekrandaki şeride ulaştırmak için küçük köprü. */
object InstallEvents {
    @Volatile
    var listener: ((String) -> Unit)? = null

    fun failed(message: String) {
        listener?.invoke(message)
    }
}
