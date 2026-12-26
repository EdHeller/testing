package android.app

import android.content.Context
import android.graphics.Css
import android.os.Bundle
import android.view.View
import android.widget.FrameLayout
import io.rocketruckus.game.Js

open class Activity : Context() {
    private var root: View? = null

    open fun onCreate(state: Bundle?) {}
    open fun onResume() {}
    open fun onPause() {}
    open fun onDestroy() {}
    @Suppress("DEPRECATION") open fun onBackPressed() {}

    fun setContentView(v: View) {
        root = v
        v.style("width", "100%")
        v.style("height", "100%")
        Js.show(v.element)
    }

    fun runOnUiThread(f: () -> Unit) = f()

    /** What Android does when an app opens. */
    internal fun launch() {
        onCreate(null)
        val layout = { root?.applyInsets(); View.drawn?.layoutChanged() }
        root?.applyInsets()
        Js.onResize { layout() }
        // Turning or resizing settles a moment after the event on iPhones.
        Js.onResize { Js.later({ layout() }, 300) }
        Js.onVisibility({ onResume() }, { onPause() })
        onResume()
    }
}

class AlertDialog private constructor() {
    class Builder(private val context: Context) {
        private var message = ""
        private var yes = "" to { _: Any?, _: Int -> }
        private var no = ""
        fun setMessage(id: Int) = apply { message = context.getString(id) }
        fun setPositiveButton(id: Int, f: (Any?, Int) -> Unit) = apply { yes = context.getString(id) to f }
        fun setNegativeButton(id: Int, @Suppress("UNUSED_PARAMETER") f: Nothing?) = apply { no = context.getString(id) }
        fun show() {
            val shade = Js.element("div")
            Js.attribute(shade, "class", "dialog")
            val card = Js.element("div")
            val text = Js.element("p")
            Js.text(text, message)
            Js.append(card, text)
            for ((label, action) in listOf(no to { }, yes.first to { yes.second(null, 0) })) {
                val b = Js.element("button")
                Js.text(b, label)
                Js.click(b) { Js.remove(shade); action() }
                Js.append(card, b)
            }
            Js.append(shade, card)
            Js.showOver(shade)
        }
    }
}
