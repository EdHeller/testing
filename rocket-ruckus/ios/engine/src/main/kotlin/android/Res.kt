package android.content.res

class ColorStateList private constructor() {
    companion object { fun valueOf(@Suppress("UNUSED_PARAMETER") c: Int) = ColorStateList() }
}

class DisplayMetrics(val density: Float)
class Resources(val displayMetrics: DisplayMetrics)
