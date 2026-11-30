package com.mira.assistant.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.SystemUpdate
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.mira.assistant.core.UpdateState
import com.mira.assistant.core.Updater

/** Ekrandaki kısa açıklama: "Mira 1.8 hazır (29.11 14:05)" gibi. */
fun updateText(state: UpdateState): String = when (state) {
    is UpdateState.None -> "Güncel"
    is UpdateState.Ready -> "Yeni sürüm hazır: ${label(state.update.versionName, state.update.builtAt)}"
    is UpdateState.Downloading -> "İndiriliyor… %${(state.progress * 100).toInt()}"
    is UpdateState.Installing -> "Kuruluyor; Android onay isterse “Güncelle”ye dokun"
    is UpdateState.NeedsPermission -> "Ayarlarda “Bu kaynaktan izin ver”i aç, sonra geri dön"
    is UpdateState.Failed -> state.message
}

private fun label(name: String, builtAt: String): String {
    val time = Updater.shortTime(builtAt)
    return if (time.isNotEmpty()) "Mira $name ($time)" else "Mira $name"
}

/** Ana ekranda, yazma alanının üstünde: yeni sürüm varsa tek dokunuşla güncelle. */
@Composable
fun UpdateBanner(state: UpdateState, onInstall: () -> Unit, onDismiss: () -> Unit) {
    AnimatedVisibility(state !is UpdateState.None, enter = fadeIn() + expandVertically(), exit = fadeOut() + shrinkVertically()) {
        val shape = RoundedCornerShape(18.dp)
        Column(
            Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 4.dp)
                .background(Palette.Surface, shape)
                .border(1.dp, Palette.Line, shape)
                .padding(start = 14.dp, end = 4.dp, top = 6.dp, bottom = 6.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.SystemUpdate, null, tint = Palette.Accent, modifier = Modifier.size(20.dp))
                Spacer(Modifier.width(10.dp))
                Text(
                    updateText(state),
                    style = MaterialTheme.typography.bodyMedium,
                    color = if (state is UpdateState.Failed) Palette.Warn else Palette.Text,
                    modifier = Modifier.weight(1f),
                )
                when (state) {
                    is UpdateState.Ready, is UpdateState.Failed, is UpdateState.NeedsPermission ->
                        LinkButton(if (state is UpdateState.Ready) "Güncelle" else "Tekrar dene", onInstall)
                    else -> Unit
                }
                if (state !is UpdateState.Downloading && state !is UpdateState.Installing) {
                    IconButton(onClick = onDismiss) { Icon(Icons.Rounded.Close, "Şimdi değil", tint = Palette.Muted, modifier = Modifier.size(18.dp)) }
                }
            }
            if (state is UpdateState.Downloading) {
                Spacer(Modifier.height(6.dp))
                LinearProgressIndicator(
                    progress = { state.progress },
                    color = Palette.Accent,
                    trackColor = Palette.Line,
                    modifier = Modifier.fillMaxWidth().padding(end = 10.dp, bottom = 4.dp),
                )
            }
        }
    }
}
