package android.view

import android.content.Context
import android.graphics.Canvas
import android.graphics.Css
import android.graphics.Insets
import android.graphics.drawable.Drawable
import io.rocketruckus.game.Js
import org.teavm.jso.JSObject

/** Android views as page elements. Sizes are in device pixels, as on Android, and become CSS pixels here. */
open class View(val context: Context) {
    internal val element: JSObject = Js.element("div")
    internal var shownAs = "block"

    init { Js.attribute(element, "class", "view") }

    internal fun style(name: String, value: String) = Js.style(element, name, value)
    internal fun px(v: Int) = "${v / Js.pixelRatio()}px"
    private fun size(name: String) = (Js.number(element, name) * Js.pixelRatio()).toInt()

    // Reading sizes from the page is slow, so a canvas remembers its own.
    private var canvas: JSObject? = null
    private var canvasWidth = 0
    private var canvasHeight = 0
    val width get() = if (canvas != null) canvasWidth else size("clientWidth")
    val height get() = if (canvas != null) canvasHeight else size("clientHeight")
    val top get() = size("offsetTop")
    val scrollY get() = size("scrollTop")

    var visibility = VISIBLE
        set(v) { field = v; style("display", if (v == GONE) "none" else shownAs) }
    var alpha = 1f
        set(v) { field = v; style("transition", "none"); style("opacity", "$v") }
    var isEnabled = true
        set(v) { field = v; Js.attribute(element, "aria-disabled", "${!v}") }
    var isClickable = false
        set(v) { field = v; if (v) style("pointer-events", "auto") }
    var contentDescription: CharSequence? = null
        set(v) { field = v; Js.attribute(element, "aria-label", v.toString()) }
    var background: Drawable? = null
        set(v) {
            field = v
            style("background-color", Css.color(v?.color ?: 0))
            style("border-radius", "${(v?.cornerRadius ?: 0f) / Js.pixelRatio()}px")
        }

    fun setBackgroundColor(c: Int) = style("background-color", Css.color(c))
    fun setPadding(l: Int, t: Int, r: Int, b: Int) = style("padding", "${px(t)} ${px(r)} ${px(b)} ${px(l)}")
    fun setOnClickListener(f: (View) -> Unit) {
        isClickable = true
        Js.attribute(element, "class", "view button")
        Js.attribute(element, "role", "button")
        Js.click(element) { if (isEnabled) f(this) }
    }
    fun scrollTo(@Suppress("UNUSED_PARAMETER") x: Int, y: Int) = Js.scroll(element, y / Js.pixelRatio())
    fun post(f: () -> Unit) = Js.later({ f() }, 0)
    fun animate() = ViewPropertyAnimator(this)
    fun performHapticFeedback(@Suppress("UNUSED_PARAMETER") kind: Int) = Js.thump()

    // ---- Views that draw themselves ----
    open fun onDraw(c: Canvas) {}
    open fun onTouchEvent(e: MotionEvent) = false
    open fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {}

    private var brush: Canvas? = null
    private var due = false

    /** Turns this into a drawing surface, the first time it wants to draw. */
    private fun becomeCanvas() {
        val surface = Js.element("canvas")
        Js.attribute(surface, "class", "surface")
        Js.append(element, surface)
        style("pointer-events", "auto")
        Js.touch(element) { action, x, y -> onTouchEvent(MotionEvent(action, (x * Js.pixelRatio()).toFloat(), (y * Js.pixelRatio()).toFloat())) }
        val w = size("clientWidth")
        val h = size("clientHeight")
        canvas = surface
        resizeCanvas(w, h)
    }

    private fun resizeCanvas(w: Int, h: Int) {
        val (ow, oh) = canvasWidth to canvasHeight
        if (w == ow && h == oh || w == 0 || h == 0) return
        canvasWidth = w
        canvasHeight = h
        brush = Canvas(Js.context(canvas!!, w, h), w, h)
        onSizeChanged(w, h, ow, oh)
    }

    internal fun layoutChanged() { if (canvas != null) resizeCanvas(size("clientWidth"), size("clientHeight")) }

    fun invalidate() {
        if (due) return
        due = true
        Js.frame {
            due = false
            if (canvas == null) { drawn = this; becomeCanvas() }
            brush?.let(::onDraw)
        }
    }
    fun postInvalidateOnAnimation() = invalidate()

    private var insetsListener: ((View, WindowInsets) -> WindowInsets)? = null
    fun setOnApplyWindowInsetsListener(f: (View, WindowInsets) -> WindowInsets) { insetsListener = f }
    internal fun applyInsets() { insetsListener?.invoke(this, WindowInsets()) }

    companion object {
        /** The one view that draws itself. */
        internal var drawn: View? = null

        const val VISIBLE = 0
        const val GONE = 8
    }
}

class ViewPropertyAnimator internal constructor(private val v: View) {
    private var to = 1f
    private var ms = 0L
    fun alpha(a: Float) = apply { to = a }
    fun setDuration(t: Long) = apply { ms = t }
    fun start() {
        Js.number(v.element, "offsetWidth") // makes the browser notice the starting value
        v.alpha = to
        v.style("transition", "opacity ${ms}ms")
    }
}

open class ViewGroup(context: Context) : View(context) {
    open class LayoutParams(val width: Int, val height: Int) {
        var topMargin = 0
        private var leftMargin = 0
        private var rightMargin = 0
        private var bottomMargin = 0
        fun setMargins(l: Int, t: Int, r: Int, b: Int) { leftMargin = l; topMargin = t; rightMargin = r; bottomMargin = b }
        internal open fun place(v: View) {
            v.style("margin", "${v.px(topMargin)} ${v.px(rightMargin)} ${v.px(bottomMargin)} ${v.px(leftMargin)}")
            if (width >= 0) v.style("width", v.px(width))
            if (height >= 0) v.style("height", v.px(height))
        }

        companion object {
            const val MATCH_PARENT = -1
            const val WRAP_CONTENT = -2
        }
    }

    internal open fun standard(): LayoutParams = LayoutParams(-1, -2)
    fun addView(v: View) = addView(v, standard())
    fun addView(v: View, p: LayoutParams) {
        beforePlacing(p)
        p.place(v)
        placed(v)
        Js.append(element, v.element)
    }
    internal open fun beforePlacing(p: LayoutParams) {}
    internal open fun placed(v: View) {}
    fun removeAllViews() = Js.clear(element)
}

object Gravity {
    const val CENTER_HORIZONTAL = 1
    const val START = 8388611
    const val CENTER_VERTICAL = 16
    const val CENTER = 17
    const val TOP = 48
    const val BOTTOM = 80
}

object HapticFeedbackConstants { const val LONG_PRESS = 0 }

/** Always a single finger; the page ignores the others. */
class MotionEvent(val actionMasked: Int, val x: Float, val y: Float) {
    val actionIndex get() = 0
    fun getPointerId(@Suppress("UNUSED_PARAMETER") index: Int) = 0
    fun findPointerIndex(id: Int) = if (id == 0) 0 else -1
    fun getX(@Suppress("UNUSED_PARAMETER") index: Int) = x
    fun getY(@Suppress("UNUSED_PARAMETER") index: Int) = y

    companion object {
        const val ACTION_DOWN = 0
        const val ACTION_UP = 1
        const val ACTION_MOVE = 2
        const val ACTION_CANCEL = 3
        const val ACTION_POINTER_UP = 6
    }
}

/** The notch, the home bar and so on. */
class WindowInsets {
    fun getInsets(@Suppress("UNUSED_PARAMETER") types: Int): Insets {
        fun at(side: String) = (Js.safeArea(side) * Js.pixelRatio()).toInt()
        return Insets(at("left"), at("top"), at("right"), at("bottom"))
    }
    object Type {
        fun systemBars() = 1
        fun displayCutout() = 2
    }
    companion object { val CONSUMED = WindowInsets() }
}
