package android.text

/** Only what the star rows need: one text with one differently colored part. */
class SpannableString(val text: String) : CharSequence by text {
    internal var span: android.text.style.ForegroundColorSpan? = null
    internal var from = 0
    internal var to = 0
    fun setSpan(what: android.text.style.ForegroundColorSpan, start: Int, end: Int, @Suppress("UNUSED_PARAMETER") flags: Int) { span = what; from = start; to = end }
    override fun toString() = text
}
