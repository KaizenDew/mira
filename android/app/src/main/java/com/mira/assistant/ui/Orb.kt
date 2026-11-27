package com.mira.assistant.ui

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.StrokeCap
import com.mira.assistant.core.Phase
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * Mira'nın canlı küresi. Sıvı gibi dalgalanan bir çekirdek: dinlerken sesine, konuşurken
 * kendi sesine göre büyür; düşünürken etrafında bir yörünge döner.
 */
@Composable
fun Orb(phase: Phase, level: Float, modifier: Modifier = Modifier) {
    val clock = rememberInfiniteTransition(label = "orb")
    val t by clock.animateFloat(0f, (2 * PI).toFloat(), infiniteRepeatable(tween(7000, easing = LinearEasing)), label = "t")
    val spin by clock.animateFloat(0f, 360f, infiniteRepeatable(tween(1400, easing = LinearEasing)), label = "spin")
    val breathe by clock.animateFloat(0f, (2 * PI).toFloat(), infiniteRepeatable(tween(4200, easing = LinearEasing)), label = "breathe")

    val lvl by animateFloatAsState(level, spring(dampingRatio = 0.55f, stiffness = Spring.StiffnessMediumLow), label = "lvl")
    val energy by animateFloatAsState(
        when (phase) {
            Phase.Idle -> 0.18f
            Phase.Listening -> 0.42f
            Phase.Thinking, Phase.Working -> 0.32f
            Phase.Speaking -> 0.5f
        },
        spring(stiffness = Spring.StiffnessLow), label = "energy",
    )
    val core by animateColorAsState(
        when (phase) {
            Phase.Listening -> Color(0xFFFFB87A)
            Phase.Working -> Color(0xFFE9B36B)
            else -> Palette.Accent
        },
        label = "core",
    )
    val ringAlpha by animateFloatAsState(if (phase == Phase.Thinking || phase == Phase.Working) 1f else 0f, label = "ring")
    val path = remember { Path() }

    Canvas(modifier) {
        val c = center
        val r = size.minDimension / 2f * 0.6f
        val pulse = 1f + sin(breathe) * 0.015f + lvl * 0.12f

        // Dış hale
        drawCircle(
            Brush.radialGradient(listOf(core.copy(alpha = 0.28f + lvl * 0.3f), Color.Transparent), c, r * (1.9f + lvl * 0.4f)),
            radius = r * (1.9f + lvl * 0.4f), center = c,
        )

        // Dalgalanan çekirdek
        path.reset()
        val n = 120
        val amp = energy * 0.11f + lvl * 0.16f
        for (i in 0..n) {
            val a = i / n.toFloat() * 2f * PI.toFloat()
            val wobble = sin(3 * a + t) * 0.45f + sin(5 * a - 2 * t) * 0.3f + cos(2 * a + 3 * t) * 0.25f
            val rr = r * pulse * (1f + wobble * amp)
            val x = c.x + cos(a) * rr
            val y = c.y + sin(a) * rr
            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
        }
        path.close()
        drawPath(
            path,
            Brush.radialGradient(
                listOf(Palette.AccentSoft, core, Palette.AccentDeep),
                center = c + Offset(-r * 0.32f, -r * 0.38f),
                radius = r * 1.7f,
            ),
        )

        // İç parıltı ve ışık
        drawCircle(
            Brush.radialGradient(listOf(Color.White.copy(alpha = 0.32f), Color.Transparent), c + Offset(-r * 0.34f, -r * 0.4f), r * 0.62f),
            radius = r * 0.62f, center = c + Offset(-r * 0.34f, -r * 0.4f),
        )
        drawCircle(
            Brush.radialGradient(listOf(Color.Transparent, Color(0x33000000)), c, r * 1.05f),
            radius = r * pulse, center = c,
        )

        // Düşünürken dönen yörünge
        if (ringAlpha > 0.01f) {
            val ringR = r * 1.32f
            drawArc(
                brush = Brush.sweepGradient(listOf(Color.Transparent, Palette.AccentSoft.copy(alpha = ringAlpha), Color.Transparent), c),
                startAngle = spin, sweepAngle = 140f, useCenter = false,
                topLeft = Offset(c.x - ringR, c.y - ringR), size = Size(ringR * 2, ringR * 2),
                style = Stroke(width = r * 0.05f, cap = StrokeCap.Round),
            )
        }
    }
}
