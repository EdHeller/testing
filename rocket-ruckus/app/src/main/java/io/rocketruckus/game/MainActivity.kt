package io.rocketruckus.game

import android.app.Activity
import android.content.SharedPreferences
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.content.res.ColorStateList
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

class MainActivity : Activity() {
    private lateinit var prefs: SharedPreferences
    private lateinit var sound: Sound
    private lateinit var game: GameView
    private lateinit var hud: FrameLayout
    private lateinit var title: TextView
    private lateinit var help: TextView
    private lateinit var weapons: LinearLayout
    private lateinit var menu: ScrollView
    private lateinit var result: FrameLayout
    private var level = 0

    private val black = Typeface.create("sans-serif-black", Typeface.NORMAL)

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        prefs = getSharedPreferences("progress", MODE_PRIVATE)
        sound = Sound(this)
        sound.on = prefs.getBoolean("sound", true)
        game = GameView(this, sound)
        game.onShot = ::showWeapons
        game.onFinished = ::finish

        hud = FrameLayout(this)
        buildHud()
        menu = ScrollView(this)
        menu.setBackgroundColor(0xE6241B3A.toInt())
        menu.isFillViewport = true
        result = FrameLayout(this)
        result.setBackgroundColor(0x99120D22.toInt())
        result.isClickable = true

        val overlay = FrameLayout(this)
        for (v in listOf(hud, menu, result)) overlay.addView(v, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        val root = FrameLayout(this)
        root.addView(game, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        root.addView(overlay, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        game.footer = dp(104)
        if (Build.VERSION.SDK_INT >= 30) root.setOnApplyWindowInsetsListener { _, insets ->
            val i = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
            for (v in listOf(hud, menu)) v.setPadding(i.left, i.top, i.right, i.bottom)
            game.footer = dp(104) + i.bottom
            WindowInsets.CONSUMED
        }
        setContentView(root)

        level = (state?.getInt("level") ?: firstUnsolved()).coerceIn(Levels.all.indices)
        play(level)
        if (state?.getBoolean("playing") != true) showMenu()
    }

    override fun onSaveInstanceState(out: Bundle) {
        super.onSaveInstanceState(out)
        out.putInt("level", level)
        out.putBoolean("playing", menu.visibility != View.VISIBLE)
    }

    override fun onResume() { super.onResume(); game.resume() }
    override fun onPause() { game.pause(); super.onPause() }
    override fun onDestroy() { sound.release(); super.onDestroy() }

    @Deprecated("Still the simplest way to handle Back on every supported version")
    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        if (menu.visibility == View.VISIBLE) super.onBackPressed() else showMenu()
    }

    // ---- Progress ----

    private fun stars(i: Int) = prefs.getInt("stars$i", 0)
    private fun firstUnsolved() = Levels.all.indices.firstOrNull { stars(it) == 0 } ?: Levels.all.lastIndex
    private fun unlocked(i: Int) = i == 0 || stars(i - 1) > 0

    // ---- Flow ----

    private fun play(i: Int) {
        level = i
        game.start(i)
        game.interactive = true
        menu.visibility = View.GONE
        result.visibility = View.GONE
        hud.visibility = View.VISIBLE
        title.text = "${i + 1}. ${Levels.all[i].name}"
        val tip = Levels.all[i].help
        help.visibility = if (tip == 0) View.GONE else View.VISIBLE
        if (tip != 0) help.setText(tip)
        showWeapons()
    }

    private fun finish(won: Boolean) {
        if (menu.visibility == View.VISIBLE) return
        game.interactive = false
        val target = Levels.all[level]
        val used = game.sim.shotsFired
        val earned = if (!won) 0 else (3 - (used - target.par).coerceAtLeast(0)).coerceAtLeast(1)
        if (earned > stars(level)) prefs.edit().putInt("stars$level", earned).apply()

        val card = column().apply {
            setPadding(dp(28), dp(24), dp(28), dp(24))
            background = shape(PANEL, 20)
            isClickable = true
        }
        card.addView(text(getString(if (won) R.string.cleared else R.string.failed), 28f, Color.WHITE, black))
        if (won) card.addView(starLine(earned, 44f))
        card.addView(text(
            if (won) getString(R.string.shots_used, used, target.par) else getString(R.string.survivors, game.sim.enemiesLeft),
            15f, SOFT).apply { setPadding(0, dp(6), 0, dp(18)) })
        val hasNext = level < Levels.all.lastIndex
        if (won && hasNext) card.addView(button(getString(R.string.next), YELLOW, GameView.INK) { play(level + 1) }, wide())
        if (won && !hasNext) card.addView(text(getString(R.string.all_done), 16f, YELLOW))
        card.addView(button(getString(R.string.retry), if (won) QUIET else YELLOW, if (won) Color.WHITE else GameView.INK) { play(level) }, wide())
        card.addView(button(getString(R.string.levels), QUIET, Color.WHITE) { showMenu() }, wide())
        result.removeAllViews()
        result.addView(card, FrameLayout.LayoutParams(dp(300), WRAP_CONTENT, Gravity.CENTER))
        result.visibility = View.VISIBLE
        result.alpha = 0f
        result.animate().alpha(1f).setDuration(220).start()
    }

    private fun showMenu() {
        game.interactive = false
        hud.visibility = View.GONE
        result.visibility = View.GONE
        val page = column().apply { setPadding(dp(16), dp(40), dp(16), dp(32)) }
        page.addView(text(getString(R.string.app_name), 40f, YELLOW, black))
        page.addView(text(getString(R.string.tagline), 16f, SOFT).apply { setPadding(0, dp(4), 0, dp(24)) })
        val next = firstUnsolved()
        for (row in Levels.all.indices.chunked(4)) {
            val line = LinearLayout(this)
            line.gravity = Gravity.CENTER
            for (i in row) line.addView(levelTile(i, i == next), LinearLayout.LayoutParams(dp(76), dp(80)).apply { setMargins(dp(4), dp(4), dp(4), dp(4)) })
            page.addView(line)
        }
        val mute = button(getString(if (sound.on) R.string.sound_on else R.string.sound_off), QUIET, Color.WHITE) {}
        mute.setOnClickListener {
            sound.on = !sound.on
            prefs.edit().putBoolean("sound", sound.on).apply()
            mute.setText(if (sound.on) R.string.sound_on else R.string.sound_off)
        }
        page.addView(mute, LinearLayout.LayoutParams(dp(180), dp(48)).apply { topMargin = dp(20) })
        menu.removeAllViews()
        menu.addView(page)
        menu.visibility = View.VISIBLE
    }

    private fun levelTile(i: Int, next: Boolean): View {
        val open = unlocked(i)
        val tile = column()
        tile.background = pressable(if (next && open) YELLOW else if (open) PANEL else 0xFF2E2449.toInt(), 14)
        val color = if (next && open) GameView.INK else if (open) Color.WHITE else 0xFF9A8FBD.toInt()
        tile.addView(text("${i + 1}", 24f, color, black))
        if (stars(i) > 0) tile.addView(starLine(stars(i), 15f))
        tile.contentDescription = "${i + 1}. ${Levels.all[i].name}"
        tile.isEnabled = open
        if (open) tile.setOnClickListener { play(i) }
        return tile
    }

    // ---- HUD ----

    private fun buildHud() {
        val top = LinearLayout(this)
        top.gravity = Gravity.CENTER_VERTICAL
        top.setPadding(dp(10), dp(10), dp(10), 0)
        top.addView(button(getString(R.string.levels), 0x66120D22, Color.WHITE) { showMenu() }, LinearLayout.LayoutParams(WRAP_CONTENT, dp(48)))
        title = text("", 17f, Color.WHITE, black)
        title.setShadowLayer(dp(2).toFloat(), 0f, dp(1).toFloat(), 0x99000000.toInt())
        top.addView(title, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        top.addView(button(getString(R.string.restart), 0x66120D22, Color.WHITE) { play(level) }, LinearLayout.LayoutParams(WRAP_CONTENT, dp(48)))
        hud.addView(top, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.TOP))

        help = text("", 15f, Color.WHITE)
        help.background = shape(0x99120D22.toInt(), 14)
        help.setPadding(dp(14), dp(8), dp(14), dp(8))
        hud.addView(help, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.TOP or Gravity.CENTER_HORIZONTAL).apply {
            setMargins(dp(20), dp(70), dp(20), 0)
        })
        weapons = LinearLayout(this)
        weapons.gravity = Gravity.CENTER
        hud.addView(weapons, FrameLayout.LayoutParams(MATCH_PARENT, dp(96), Gravity.BOTTOM))
    }

    private fun showWeapons() {
        if (game.sim.shotsFired > 0) help.visibility = View.GONE
        weapons.removeAllViews()
        for ((w, left) in game.sim.ammo.toSortedMap()) {
            val chosen = w == game.weapon && left > 0
            val name = getString(when (w) {
                Weapon.ROCKET -> R.string.rocket
                Weapon.GRENADE -> R.string.grenade
                Weapon.CLUSTER -> R.string.cluster
                Weapon.VORTEX -> R.string.vortex
            })
            val b = column()
            b.background = pressable(if (chosen) GameView.colorOf(w) else 0xFF3B3059.toInt(), 14)
            val color = if (chosen) GameView.INK else Color.WHITE
            b.addView(text("$left", 24f, color, black))
            b.addView(text(name, 13f, color))
            b.alpha = if (left > 0) 1f else 0.4f
            b.contentDescription = "$name, $left"
            b.isEnabled = left > 0
            b.setOnClickListener { game.weapon = w; showWeapons() }
            weapons.addView(b, LinearLayout.LayoutParams(dp(82), dp(68)).apply { setMargins(dp(5), 0, dp(5), 0) })
        }
    }

    // ---- Small view helpers ----

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
    private fun wide() = LinearLayout.LayoutParams(MATCH_PARENT, dp(50)).apply { topMargin = dp(8) }

    private fun column() = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        gravity = Gravity.CENTER
    }

    private fun text(s: String, size: Float, color: Int, face: Typeface = Typeface.DEFAULT) = TextView(this).apply {
        text = s
        textSize = size
        typeface = face
        gravity = Gravity.CENTER
        setTextColor(color)
    }

    private fun starLine(n: Int, size: Float) = text("", size, YELLOW).apply {
        val s = android.text.SpannableString("★★★")
        if (n < 3) s.setSpan(android.text.style.ForegroundColorSpan(0x55FFFFFF), n, 3, 0)
        text = s
        contentDescription = "$n / 3"
    }

    private fun shape(color: Int, radius: Int) = GradientDrawable().apply {
        setColor(color)
        cornerRadius = dp(radius).toFloat()
    }

    private fun pressable(color: Int, radius: Int) =
        RippleDrawable(ColorStateList.valueOf(0x44FFFFFF), shape(color, radius), shape(Color.WHITE, radius))

    private fun button(label: String, color: Int, ink: Int, action: () -> Unit) = text(label, 16f, ink, Typeface.DEFAULT_BOLD).apply {
        background = pressable(color, 14)
        setPadding(dp(14), 0, dp(14), 0)
        setOnClickListener { action() }
    }

    private companion object {
        const val YELLOW = 0xFFFFC93C.toInt()
        const val PANEL = 0xFF4A3B7C.toInt()
        const val QUIET = 0xFF5E4F92.toInt()
        const val SOFT = 0xFFD9D0F2.toInt()
    }
}
