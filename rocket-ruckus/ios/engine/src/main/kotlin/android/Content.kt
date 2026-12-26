package android.content

import android.content.res.DisplayMetrics
import android.content.res.Resources
import io.rocketruckus.game.Js
import io.rocketruckus.game.R

open class Context {
    val resources = Resources(DisplayMetrics(Js.pixelRatio().toFloat()))
    fun getString(id: Int) = R.string.texts[id]
    /** Texts use only %1$d and %1$s style places. */
    fun getString(id: Int, vararg values: Any): String {
        var s = R.string.texts[id]
        values.forEachIndexed { i, v -> s = s.replace("%${i + 1}\$d", "$v").replace("%${i + 1}\$s", "$v") }
        return s
    }
    fun getSharedPreferences(name: String, @Suppress("UNUSED_PARAMETER") mode: Int) = SharedPreferences(name)

    companion object { const val MODE_PRIVATE = 0 }
}

/** Saved as one "key=value" line per entry. No value in the game contains a line break. */
class SharedPreferences internal constructor(private val name: String) {
    private val all = LinkedHashMap<String, String>()

    init { for (l in Js.load(name).orEmpty().lines()) if ('=' in l) all[l.substringBefore('=')] = l.substringAfter('=') }

    fun contains(key: String) = key in all
    fun getInt(key: String, other: Int) = all[key]?.toIntOrNull() ?: other
    fun getBoolean(key: String, other: Boolean) = all[key]?.let { it == "true" } ?: other
    fun getString(key: String, other: String?) = all[key] ?: other
    fun edit() = Editor()

    inner class Editor {
        fun putInt(key: String, v: Int) = apply { all[key] = "$v" }
        fun putBoolean(key: String, v: Boolean) = apply { all[key] = "$v" }
        fun putString(key: String, v: String?) = apply { if (v == null) all.remove(key) else all[key] = v }
        fun apply() = Js.save(name, all.entries.joinToString("\n") { "${it.key}=${it.value}" })
    }
}
