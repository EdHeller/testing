package android.graphics.drawable

import android.content.res.ColorStateList

open class Drawable(internal var color: Int = 0, var cornerRadius: Float = 0f)

class GradientDrawable : Drawable() {
    fun setColor(c: Int) { color = c }
}

/** Pressing feedback is in the page's style sheet, so only the content matters. */
class RippleDrawable(@Suppress("UNUSED_PARAMETER") ripple: ColorStateList, content: Drawable, @Suppress("UNUSED_PARAMETER") mask: Drawable) :
    Drawable(content.color, content.cornerRadius)
