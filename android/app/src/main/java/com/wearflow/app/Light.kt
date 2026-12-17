package com.wearflow.app

import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp

val Cyan = Color(0xFF06B6D4)
val CyanDeep = Color(0xFF0891B2)
val CyanWash = Color(0xFFECFEFF)

private val fade = Cyan.copy(alpha = 0f)

fun Modifier.lightBar() = drawWithCache {
    val y = size.height / 2
    val line = Path().apply {
        moveTo(0f, y)
        lineTo(size.width, y)
    }
    val brush = Brush.horizontalGradient(listOf(fade, Cyan, Cyan, fade))
    val core = Stroke(2.dp.toPx(), cap = StrokeCap.Round)
    val halo = (1..5).map { Stroke(core.width + it * 2.dp.toPx()) }
    onDrawBehind {
        halo.forEach { drawPath(line, brush, alpha = .07f, style = it) }
        drawPath(line, brush, style = core)
    }
}

// The sweep starts offscreen and fades before the floating garment picker.
fun Modifier.studioLight() = drawWithCache {
    val w = size.width
    val h = size.height
    fun sweep(offset: Float) = Path().apply {
        moveTo(-.12f * w, h * .78f + offset)
        cubicTo(w * .21f, h * .48f - offset, w * .64f, h * .65f + offset, w, h * .3f - offset)
    }
    val ray = sweep(0f)
    val echo = sweep(24.dp.toPx())
    val light = Brush.horizontalGradient(
        0f to Cyan.copy(.6f), .22f to Cyan, .72f to Cyan, .95f to fade, 1f to fade
    )
    val halo = (1..10).map { Stroke((it * 3).dp.toPx()) }
    val core = Stroke(1.6.dp.toPx())
    val highlight = Stroke(.55.dp.toPx())
    val edge = Stroke(.8.dp.toPx())
    onDrawBehind {
        halo.forEachIndexed { i, stroke ->
            drawPath(ray, light, alpha = .075f - i * .007f, style = stroke)
        }
        drawPath(ray, light, style = core)
        drawPath(ray, White, alpha = .85f, style = highlight)
        drawPath(echo, light, alpha = .45f, style = edge)
    }
}
