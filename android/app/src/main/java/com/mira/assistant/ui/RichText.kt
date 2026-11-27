package com.mira.assistant.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private sealed interface Block {
    data class Para(val text: AnnotatedString, val heading: Boolean) : Block
    data class Bullet(val marker: String, val text: AnnotatedString) : Block
    data class Code(val text: String) : Block
}

/** Asistan cevaplarındaki sade Markdown: **kalın**, `kod`, başlık, madde ve kod bloğu. */
@Composable
fun RichText(text: String, modifier: Modifier = Modifier, caret: Boolean = false) {
    val blocks = remember(text) { parse(text) }
    SelectionContainer(modifier) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            blocks.forEachIndexed { i, block ->
                val last = i == blocks.lastIndex
                when (block) {
                    is Block.Para -> Text(
                        withCaret(block.text, caret && last),
                        style = if (block.heading) MaterialTheme.typography.titleMedium else MaterialTheme.typography.bodyLarge,
                    )
                    is Block.Bullet -> Row {
                        Text(block.marker, color = Palette.Accent, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.padding(end = 10.dp))
                        Text(withCaret(block.text, caret && last), style = MaterialTheme.typography.bodyLarge)
                    }
                    is Block.Code -> Text(
                        block.text,
                        fontFamily = FontFamily.Monospace,
                        fontSize = 13.sp,
                        color = Palette.AccentSoft,
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(Palette.Bg, RoundedCornerShape(12.dp))
                            .horizontalScroll(rememberScrollState())
                            .padding(12.dp),
                    )
                }
            }
            if (blocks.isEmpty() && caret) Text(withCaret(AnnotatedString(""), true), style = MaterialTheme.typography.bodyLarge)
        }
    }
}

private fun withCaret(s: AnnotatedString, caret: Boolean): AnnotatedString =
    if (!caret) s else buildAnnotatedString {
        append(s)
        withStyle(SpanStyle(color = Palette.Accent)) { append(" ▍") }
    }

private fun parse(text: String): List<Block> {
    val out = ArrayList<Block>()
    val lines = text.replace("\r", "").split('\n')
    val para = StringBuilder()
    fun flush() {
        if (para.isNotBlank()) out += Block.Para(inline(para.toString().trim()), false)
        para.clear()
    }
    var i = 0
    while (i < lines.size) {
        val line = lines[i]
        val trimmed = line.trim()
        when {
            trimmed.startsWith("```") -> {
                flush()
                val code = StringBuilder()
                i++
                while (i < lines.size && !lines[i].trim().startsWith("```")) {
                    code.appendLine(lines[i])
                    i++
                }
                out += Block.Code(code.toString().trimEnd())
            }
            trimmed.isEmpty() -> flush()
            trimmed.startsWith("#") -> {
                flush()
                out += Block.Para(inline(trimmed.trimStart('#').trim()), true)
            }
            Regex("^[-*•]\\s+").containsMatchIn(trimmed) -> {
                flush()
                out += Block.Bullet("•", inline(trimmed.replaceFirst(Regex("^[-*•]\\s+"), "")))
            }
            Regex("^\\d+[.)]\\s+").containsMatchIn(trimmed) -> {
                flush()
                val marker = trimmed.substringBefore(' ')
                out += Block.Bullet(marker, inline(trimmed.substringAfter(' ').trim()))
            }
            else -> {
                if (para.isNotEmpty()) para.append(' ')
                para.append(trimmed)
            }
        }
        i++
    }
    flush()
    return out
}

private fun inline(s: String): AnnotatedString = buildAnnotatedString {
    var i = 0
    while (i < s.length) {
        when {
            s.startsWith("**", i) && s.indexOf("**", i + 2) > i + 2 -> {
                val end = s.indexOf("**", i + 2)
                withStyle(SpanStyle(fontWeight = FontWeight.SemiBold, color = Palette.Text)) { append(s.substring(i + 2, end)) }
                i = end + 2
            }
            s[i] == '`' && s.indexOf('`', i + 1) > i + 1 -> {
                val end = s.indexOf('`', i + 1)
                withStyle(SpanStyle(fontFamily = FontFamily.Monospace, color = Palette.AccentSoft, background = Palette.Bg)) {
                    append(s.substring(i + 1, end))
                }
                i = end + 1
            }
            s[i] == '[' && s.indexOf("](", i) > i && s.indexOf(')', s.indexOf("](", i)) > 0 -> {
                // [metin](bağlantı) -> metin
                val mid = s.indexOf("](", i)
                val end = s.indexOf(')', mid)
                withStyle(SpanStyle(color = Palette.Sky)) { append(s.substring(i + 1, mid)) }
                i = end + 1
            }
            else -> {
                append(s[i])
                i++
            }
        }
    }
}
