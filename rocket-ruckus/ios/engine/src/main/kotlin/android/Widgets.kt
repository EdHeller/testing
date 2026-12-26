package android.widget

import android.content.Context
import android.graphics.Css
import android.graphics.Typeface
import android.text.SpannableString
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import io.rocketruckus.game.Js

class FrameLayout(context: Context) : ViewGroup(context) {
    init { shownAs = "grid"; style("display", "grid"); style("grid-template", "minmax(0,1fr) / minmax(0,1fr)") }

    class LayoutParams(w: Int, h: Int, private val gravity: Int = Gravity.TOP) : ViewGroup.LayoutParams(w, h) {
        override fun place(v: View) {
            super.place(v)
            v.style("grid-area", "1 / 1")
            v.style("justify-self", if (width == MATCH_PARENT) "stretch" else if (gravity and 7 == Gravity.CENTER_HORIZONTAL) "center" else "start")
            v.style("align-self", if (height == MATCH_PARENT) "stretch" else when (gravity and 112) {
                Gravity.BOTTOM -> "end"
                Gravity.CENTER_VERTICAL -> "center"
                else -> "start"
            })
        }
    }
    override fun standard() = LayoutParams(-1, -1)
}

class LinearLayout(context: Context) : ViewGroup(context) {
    init { shownAs = "flex"; style("display", "flex") }

    var orientation = HORIZONTAL
        set(v) { field = v; style("flex-direction", if (v == VERTICAL) "column" else "row"); align() }
    var gravity = Gravity.TOP
        set(v) { field = v; align() }

    private fun align() {
        val across = if (gravity and 7 == Gravity.CENTER_HORIZONTAL) "center" else "flex-start"
        val down = if (gravity and 112 == Gravity.CENTER_VERTICAL) "center" else "flex-start"
        style("justify-content", if (orientation == VERTICAL) down else across)
        style("align-items", if (orientation == VERTICAL) across else down)
    }

    class LayoutParams(w: Int, h: Int, private val weight: Float = 0f) : ViewGroup.LayoutParams(w, h) {
        internal var vertical = false
        override fun place(v: View) {
            super.place(v)
            if (weight > 0) v.style("flex", "$weight 1 0") else v.style("flex", "none")
            if (vertical && width == MATCH_PARENT) v.style("align-self", "stretch")
        }
    }
    override fun standard() = LayoutParams(if (orientation == VERTICAL) -1 else -2, -2)
    override fun beforePlacing(p: ViewGroup.LayoutParams) { (p as? LayoutParams)?.vertical = orientation == VERTICAL }

    companion object {
        const val HORIZONTAL = 0
        const val VERTICAL = 1
    }
}

class ScrollView(context: Context) : ViewGroup(context) {
    init { style("overflow-y", "auto"); style("pointer-events", "auto"); style("position", "relative"); style("touch-action", "pan-y"); style("-webkit-overflow-scrolling", "touch") }
    /** Children fill at least the height of the screen. */
    var isFillViewport = false
    override fun beforePlacing(p: ViewGroup.LayoutParams) {}
    override fun placed(v: View) { if (isFillViewport) v.style("min-height", "100%") }
}

class TextView(context: Context) : View(context) {
    private val inner = Js.element("span")

    init {
        shownAs = "flex"
        style("display", "flex")
        Js.append(element, inner)
    }

    var text: CharSequence = ""
        set(v) {
            field = v
            val span = (v as? SpannableString)?.span
            Js.clear(inner)
            if (span == null) { Js.text(inner, v.toString()); return }
            for ((part, color) in listOf(v.toString().substring(0, v.from) to null, v.toString().substring(v.from, v.to) to span.color)) {
                val e = Js.element("span")
                Js.text(e, part)
                if (color != null) Js.style(e, "color", Css.color(color))
                Js.append(inner, e)
            }
        }
    fun setText(id: Int) { text = context.getString(id) }
    var textSize = 14f
        set(v) { field = v; style("font-size", "${v}px") }
    var typeface: Typeface = Typeface.DEFAULT
        set(v) { field = v; style("font-weight", "${v.weight}") }
    var gravity = Gravity.START
        set(v) {
            field = v
            val center = v and 7 == Gravity.CENTER_HORIZONTAL
            style("justify-content", if (center) "center" else "flex-start")
            style("text-align", if (center) "center" else "left")
            style("align-items", if (v and 112 == Gravity.CENTER_VERTICAL) "center" else "flex-start")
        }
    fun setTextColor(c: Int) = style("color", Css.color(c))
    fun setShadowLayer(r: Float, x: Float, y: Float, c: Int) {
        val k = Js.pixelRatio()
        style("text-shadow", "${x / k}px ${y / k}px ${r / k}px ${Css.color(c)}")
    }
}
