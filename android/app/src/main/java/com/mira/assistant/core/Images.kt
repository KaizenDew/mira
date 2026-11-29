package com.mira.assistant.core

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ImageDecoder
import android.net.Uri
import android.util.Base64
import java.io.ByteArrayOutputStream
import kotlin.math.max
import kotlin.math.roundToInt

/** Sohbete eklenen görsel: sunucuya giden adres ve sohbette gösterilen küçük önizleme. */
data class ChatImage(val dataUrl: String, val thumb: Bitmap)

object ChatImages {
    /** Sunucu bir mesajda en fazla 4 görsel kabul eder (web arayüzüyle aynı). */
    const val MAX = 4
    private const val MAX_SIDE = 1600
    private const val THUMB_SIDE = 240

    /**
     * Görseli açar, yönünü düzeltir (ImageDecoder EXIF'e bakar), uzun kenarı 1600 piksele küçültür
     * ve "data:image/jpeg;base64,..." olarak hazırlar. Ağ ya da ana iş parçacığı dışında çağır.
     */
    fun prepare(context: Context, uri: Uri): ChatImage {
        val source = ImageDecoder.createSource(context.contentResolver, uri)
        val decoded = ImageDecoder.decodeBitmap(source) { decoder, info, _ ->
            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
            val side = max(info.size.width, info.size.height)
            if (side > MAX_SIDE) {
                val scale = MAX_SIDE.toFloat() / side
                decoder.setTargetSize(
                    (info.size.width * scale).roundToInt().coerceAtLeast(1),
                    (info.size.height * scale).roundToInt().coerceAtLeast(1),
                )
            }
        }
        // Saydam PNG'ler JPEG'de siyah görünmesin: beyaz zemine çiz
        val flat = Bitmap.createBitmap(decoded.width, decoded.height, Bitmap.Config.ARGB_8888)
        Canvas(flat).apply {
            drawColor(Color.WHITE)
            drawBitmap(decoded, 0f, 0f, null)
        }
        if (flat !== decoded) decoded.recycle()
        val bytes = ByteArrayOutputStream().use { out ->
            flat.compress(Bitmap.CompressFormat.JPEG, 85, out)
            out.toByteArray()
        }
        val thumbScale = THUMB_SIDE.toFloat() / max(flat.width, flat.height)
        val thumb = if (thumbScale < 1f) {
            Bitmap.createScaledBitmap(
                flat,
                (flat.width * thumbScale).roundToInt().coerceAtLeast(1),
                (flat.height * thumbScale).roundToInt().coerceAtLeast(1),
                true,
            ).also { flat.recycle() }
        } else {
            flat
        }
        return ChatImage("data:image/jpeg;base64," + Base64.encodeToString(bytes, Base64.NO_WRAP), thumb)
    }
}
