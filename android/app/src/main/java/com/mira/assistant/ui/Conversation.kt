package com.mira.assistant.ui

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.PhoneAndroid
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mira.assistant.core.ApprovalEntry
import com.mira.assistant.core.AssistantEntry
import com.mira.assistant.core.Decision
import com.mira.assistant.core.Entry
import com.mira.assistant.core.NoteEntry
import com.mira.assistant.core.Phase
import com.mira.assistant.core.Tone
import com.mira.assistant.core.ToolLabels
import com.mira.assistant.core.ToolRun
import com.mira.assistant.core.ToolState
import com.mira.assistant.core.UserEntry
import org.json.JSONObject

@Composable
fun EntryView(entry: Entry, onApprove: (String, Boolean) -> Unit) {
    when (entry) {
        is UserEntry -> UserBubble(entry.text, entry.images)
        is AssistantEntry -> AssistantBlock(entry)
        is ApprovalEntry -> ApprovalCard(entry, onApprove)
        is NoteEntry -> NoteLine(entry)
    }
}

@Composable
private fun UserBubble(text: String, images: List<android.graphics.Bitmap> = emptyList()) {
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (images.isNotEmpty()) {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                images.forEachIndexed { i, bmp ->
                    androidx.compose.foundation.Image(
                        bitmap = bmp.asImageBitmap(),
                        contentDescription = "Eklenen görsel ${i + 1}",
                        contentScale = androidx.compose.ui.layout.ContentScale.Crop,
                        modifier = Modifier.size(72.dp).clip(RoundedCornerShape(14.dp)),
                    )
                }
            }
        }
        if (text.isNotBlank()) {
            Text(
                text,
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier
                    .widthIn(max = 320.dp)
                    .background(Palette.SurfaceHigh, RoundedCornerShape(22.dp, 22.dp, 6.dp, 22.dp))
                    .padding(horizontal = 16.dp, vertical = 11.dp),
            )
        }
    }
}

@Composable
fun AssistantBlock(entry: AssistantEntry, modifier: Modifier = Modifier) {
    Row(modifier.fillMaxWidth()) {
        // Canlı küre yalnızca yazılan cevapta: eski mesajlarda sabit işaret (kaydırma akıcı kalsın)
        val mark = Modifier.padding(top = 2.dp).size(22.dp)
        if (entry.streaming) {
            Orb(phase = Phase.Thinking, level = 0f, modifier = mark)
        } else {
            Box(mark.padding(4.dp).background(Brush.radialGradient(listOf(Palette.AccentSoft, Palette.Accent, Palette.AccentDeep)), CircleShape))
        }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (entry.tools.isNotEmpty()) ToolChips(entry.tools)
            if (entry.text.isNotEmpty() || entry.streaming) {
                if (entry.text.isEmpty()) TypingDots() else RichText(entry.text, caret = entry.streaming)
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ToolChips(tools: List<ToolRun>) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        tools.forEach { tool ->
            val color = when (tool.state) {
                ToolState.Running -> Palette.Accent
                ToolState.Ok -> Palette.Ok
                ToolState.Failed -> Palette.Error
            }
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier
                    .border(BorderStroke(1.dp, color.copy(alpha = 0.35f)), RoundedCornerShape(50))
                    .background(color.copy(alpha = 0.08f), RoundedCornerShape(50))
                    .padding(start = 8.dp, end = 11.dp, top = 5.dp, bottom = 5.dp),
            ) {
                when (tool.state) {
                    ToolState.Running -> CircularProgressIndicator(color = color, strokeWidth = 1.6.dp, modifier = Modifier.size(12.dp))
                    ToolState.Ok -> Icon(Icons.Rounded.Check, null, tint = color, modifier = Modifier.size(14.dp))
                    ToolState.Failed -> Icon(Icons.Rounded.Close, null, tint = color, modifier = Modifier.size(14.dp))
                }
                Spacer(Modifier.width(6.dp))
                Text(ToolLabels.of(tool.name), style = MaterialTheme.typography.labelMedium, color = Palette.Text.copy(alpha = 0.85f))
            }
        }
        tools.lastOrNull { it.state == ToolState.Failed && it.detail.isNotBlank() }?.let {
            Text(it.detail, style = MaterialTheme.typography.labelMedium, color = Palette.Error, modifier = Modifier.fillMaxWidth())
        }
    }
}

@Composable
fun TypingDots() {
    val clock = rememberInfiniteTransition(label = "dots")
    Row(horizontalArrangement = Arrangement.spacedBy(5.dp), modifier = Modifier.padding(vertical = 8.dp)) {
        repeat(3) { i ->
            val a by clock.animateFloat(
                0.25f, 1f,
                infiniteRepeatable(tween(520, delayMillis = i * 140, easing = LinearEasing), RepeatMode.Reverse),
                label = "dot$i",
            )
            Box(Modifier.size(7.dp).alpha(a).background(Palette.Accent, CircleShape))
        }
    }
}

@Composable
fun ApprovalCard(entry: ApprovalEntry, onApprove: (String, Boolean) -> Unit) {
    val pending = entry.decision == Decision.Pending
    val tint = if (pending) Palette.Warn else Palette.Muted
    Column(
        Modifier
            .fillMaxWidth()
            .border(BorderStroke(1.dp, tint.copy(alpha = 0.45f)), RoundedCornerShape(20.dp))
            .background(tint.copy(alpha = 0.06f), RoundedCornerShape(20.dp))
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.Shield, null, tint = tint, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(8.dp))
            Text("İzin gerekiyor · ${ToolLabels.of(entry.tool)}", style = MaterialTheme.typography.titleMedium, color = Palette.Text)
        }
        val args = prettyArgs(entry.arguments)
        if (args.isNotBlank()) {
            // Onaylanacak komut kısaltılmaz: tamamı kaydırılarak okunur
            Text(
                args,
                fontFamily = FontFamily.Monospace,
                fontSize = 12.5.sp,
                color = Palette.Text.copy(alpha = 0.85f),
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(max = 180.dp)
                    .background(Palette.Bg, RoundedCornerShape(12.dp))
                    .verticalScroll(rememberScrollState())
                    .padding(12.dp),
            )
        }
        if (pending) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(
                    onClick = { onApprove(entry.callId, true) },
                    colors = ButtonDefaults.buttonColors(containerColor = Palette.Accent),
                    modifier = Modifier.weight(1f),
                ) { Text("İzin ver") }
                OutlinedButton(onClick = { onApprove(entry.callId, false) }, modifier = Modifier.weight(1f)) { Text("Reddet") }
            }
        } else {
            Text(
                when (entry.decision) {
                    Decision.Approved -> "İzin verildi"
                    Decision.Rejected -> "Reddedildi"
                    Decision.Expired -> "Süre doldu, işlem yapılmadı"
                    Decision.Pending -> ""
                },
                style = MaterialTheme.typography.labelMedium,
                color = if (entry.decision == Decision.Approved) Palette.Ok else Palette.Muted,
            )
        }
    }
}

@Composable
fun NoteLine(note: NoteEntry) {
    val (icon, color) = when (note.tone) {
        Tone.Device -> Icons.Rounded.PhoneAndroid to Palette.Sky
        Tone.Reminder -> Icons.Rounded.NotificationsActive to Palette.Warn
        Tone.Error -> Icons.Rounded.ErrorOutline to Palette.Error
        Tone.Info -> null to Palette.Muted
    }
    Row(
        Modifier.fillMaxWidth().padding(vertical = 2.dp),
        horizontalArrangement = if (note.tone == Tone.Device) Arrangement.Start else Arrangement.Center,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (icon != null) {
            Icon(icon, null, tint = color, modifier = Modifier.size(16.dp))
            Spacer(Modifier.width(8.dp))
        }
        Text(
            note.text,
            style = MaterialTheme.typography.bodyMedium,
            color = if (note.tone == Tone.Device) Palette.Text else color,
            textAlign = if (note.tone == Tone.Device) TextAlign.Start else TextAlign.Center,
        )
    }
}

fun prettyArgs(raw: String): String = runCatching {
    val obj = JSONObject(raw)
    obj.keys().asSequence().joinToString("\n") { k -> "$k: ${obj.opt(k)}" }
}.getOrElse { raw }

fun phaseLabel(phase: Phase): String = when (phase) {
    Phase.Idle -> "Hazır"
    Phase.Listening -> "Dinliyorum"
    Phase.Thinking -> "Düşünüyorum"
    Phase.Working -> "Çalışıyorum"
    Phase.Speaking -> "Konuşuyorum"
}
