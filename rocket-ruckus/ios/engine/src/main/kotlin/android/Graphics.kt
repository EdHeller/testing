package android.graphics

import io.rocketruckus.game.Js
import org.teavm.jso.JSObject

/** The parts of Android's drawing classes that the game uses, on top of an HTML canvas. */
internal object Css {
    private val known = HashMap<Int, String>()
    fun color(c: Int) = known.getOrPut(c) {
        if (known.size > 4000) known.clear()
        "rgba(${c shr 16 and 255},${c shr 8 and 255},${c and 255},${(c ushr 24) / 255.0})"
    }
}

object Color { const val WHITE = -1 }

class Typeface private constructor(val weight: Int) {
    companion object {
        const val NORMAL = 0
        val DEFAULT = Typeface(400)
        val DEFAULT_BOLD = Typeface(700)
        fun create(family: String, @Suppress("UNUSED_PARAMETER") style: Int) = if ("black" in family) Typeface(900) else DEFAULT
    }
}

open class Shader { enum class TileMode { CLAMP } }

class LinearGradient(val x0: Float, val y0: Float, val x1: Float, val y1: Float, val from: Int, val to: Int, @Suppress("UNUSED_PARAMETER") mode: TileMode) : Shader()

class Paint(@Suppress("UNUSED_PARAMETER") flags: Int = 0) {
    enum class Style { FILL, STROKE }
    enum class Cap(val css: String) { BUTT("butt"), ROUND("round") }
    enum class Join(val css: String) { MITER("miter"), ROUND("round") }

    var style = Style.FILL
    var strokeCap = Cap.BUTT
    var strokeJoin = Join.MITER
    var strokeWidth = 0f
    var color = -0x1000000
    var shader: Shader? = null
    var alpha: Int
        get() = color ushr 24
        set(a) { color = color and 0xFFFFFF or (a.coerceIn(0, 255) shl 24) }

    companion object { const val ANTI_ALIAS_FLAG = 1 }
}

class Path {
    internal var js: JSObject = Js.path()
    fun reset() { js = Js.path() }
    fun moveTo(x: Float, y: Float) = Js.moveTo(js, x, y)
    fun lineTo(x: Float, y: Float) = Js.lineTo(js, x, y)
    fun quadTo(a: Float, b: Float, x: Float, y: Float) = Js.quadTo(js, a, b, x, y)
    fun close() = Js.close(js)
}

class Canvas(private val c: JSObject, private val width: Int, private val height: Int) {
    /** Sets up the colors, and returns whether to stroke. */
    private fun use(p: Paint): Boolean {
        val stroke = p.style == Paint.Style.STROKE
        if (stroke) Js.strokeStyle(c, Css.color(p.color), p.strokeWidth, p.strokeCap.css, p.strokeJoin.css) else Js.fillStyle(c, Css.color(p.color))
        return stroke
    }

    fun save() = Js.push(c)
    fun restore() = Js.pop(c)
    fun translate(x: Float, y: Float) = Js.translate(c, x, y)
    fun scale(x: Float, y: Float) = Js.scale(c, x, y)
    fun rotate(degrees: Float) = Js.rotate(c, degrees)

    fun drawPaint(p: Paint) {
        val g = p.shader as? LinearGradient
        if (g == null) use(p) else Js.gradient(c, g.x0, g.y0, g.x1, g.y1, Css.color(g.from), Css.color(g.to))
        Js.rect(c, 0f, 0f, width.toFloat(), height.toFloat())
        Js.paint(c, false)
    }

    fun drawCircle(x: Float, y: Float, r: Float, p: Paint) {
        if (r > 0) { Js.arc(c, x, y, r, r, 0f, 360f, false); Js.paint(c, use(p)) }
    }

    fun drawOval(l: Float, t: Float, r: Float, b: Float, p: Paint) {
        if (r > l && b > t) { Js.arc(c, (l + r) / 2, (t + b) / 2, (r - l) / 2, (b - t) / 2, 0f, 360f, false); Js.paint(c, use(p)) }
    }

    fun drawArc(l: Float, t: Float, r: Float, b: Float, from: Float, sweep: Float, pie: Boolean, p: Paint) {
        if (r > l && b > t) { Js.arc(c, (l + r) / 2, (t + b) / 2, (r - l) / 2, (b - t) / 2, from, sweep, pie); Js.paint(c, use(p)) }
    }

    fun drawRect(l: Float, t: Float, r: Float, b: Float, p: Paint) {
        if (r > l && b > t) { Js.rect(c, l, t, r - l, b - t); Js.paint(c, use(p)) }
    }

    fun drawRoundRect(l: Float, t: Float, r: Float, b: Float, rx: Float, @Suppress("UNUSED_PARAMETER") ry: Float, p: Paint) {
        if (r > l && b > t) { Js.roundRect(c, l, t, r, b, minOf(rx, (r - l) / 2, (b - t) / 2)); Js.paint(c, use(p)) }
    }

    fun drawLine(a: Float, b: Float, x: Float, y: Float, p: Paint) {
        Js.strokeStyle(c, Css.color(p.color), p.strokeWidth, p.strokeCap.css, p.strokeJoin.css)
        Js.line(c, a, b, x, y)
        Js.paint(c, true)
    }

    fun drawPath(path: Path, p: Paint) = Js.paint(c, path.js, use(p))
}

class Insets(val left: Int, val top: Int, val right: Int, val bottom: Int)
