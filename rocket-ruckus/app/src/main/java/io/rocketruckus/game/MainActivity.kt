package io.rocketruckus.game

import android.app.Activity
import android.app.AlertDialog
import android.content.SharedPreferences
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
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
import java.util.concurrent.Executors

class MainActivity : Activity() {
    private enum class Page { HOME, LEVELS, WORKSHOP, SHOP, NONE }

    private lateinit var prefs: SharedPreferences
    private lateinit var sound: Sound
    private lateinit var game: GameView
    private lateinit var hud: FrameLayout
    private lateinit var title: TextView
    private lateinit var status: TextView
    private lateinit var restart: TextView
    private lateinit var help: TextView
    private lateinit var weapons: LinearLayout
    private lateinit var menu: ScrollView
    private lateinit var result: FrameLayout
    private var page = Page.HOME

    /** Campaign level on screen, or -1 while the screen shows a run (or its backdrop). */
    private var level = 0
    private var run: Run? = null
    /** True while the game view holds the run's current stage, so Continue can pick it up mid-fight. */
    private var runLive = false

    private lateinit var owned: Kit
    private val black = Typeface.create("sans-serif-black", Typeface.NORMAL)

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        prefs = getSharedPreferences("progress", MODE_PRIVATE)
        owned = Kit.load(prefs.getString("workshop", null))
        run = Run.load(prefs.getString("run", null))
        // Stars from before there were coins count too.
        if (!prefs.contains("coins")) coins = Levels.all.indices.sumOf { stars(it) } * COINS_PER_STAR
        sound = Sound(this)
        sound.on = prefs.getBoolean("sound", true)
        game = GameView(this, sound)
        game.onShot = ::showWeapons
        game.onFinished = { won -> if (runLive) finishStage(won) else finishLevel(won) }

        hud = FrameLayout(this)
        buildHud()
        menu = ScrollView(this)
        menu.isFillViewport = true
        result = FrameLayout(this)
        result.setBackgroundColor(0x99120D22.toInt())
        result.isClickable = true
        result.visibility = View.GONE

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
        backdrop()
        showHome()
    }

    override fun onResume() { super.onResume(); game.resume() }
    override fun onPause() { game.pause(); saveRun(); super.onPause() }
    override fun onDestroy() {
        builder.shutdownNow()
        job++
        sound.release()
        super.onDestroy()
    }

    @Deprecated("Still the simplest way to handle Back on every supported version")
    @Suppress("DEPRECATION")
    override fun onBackPressed() = when (page) {
        Page.HOME -> super.onBackPressed()
        else -> showHome()
    }

    // ---- Progress ----

    private fun stars(i: Int) = prefs.getInt("stars${Levels.all[i].id}", 0)
    private fun firstUnsolved() = Levels.all.indices.firstOrNull { stars(it) == 0 } ?: Levels.all.lastIndex
    private fun unlocked(i: Int) = i == 0 || stars(i - 1) > 0 || stars(i) > 0
    private var coins
        get() = prefs.getInt("coins", 0)
        set(value) = prefs.edit().putInt("coins", value).apply()

    private fun saveRun() = prefs.edit().putString("run", run?.save()).apply()

    // ---- Campaign ----

    private fun play(i: Int) {
        level = i
        runLive = false
        val l = Levels.all[i]
        enter(Level(l.name, l.shots + owned.shots, l.par, l.map, l.help), owned, i / 5)
        title.text = getString(R.string.numbered, i + 1, l.name)
        status.visibility = View.GONE
        restart.visibility = View.VISIBLE
    }

    private fun finishLevel(won: Boolean) {
        if (level < 0) return
        val target = Levels.all[level]
        val used = game.sim.shotsFired
        val earned = if (!won) 0 else (3 - (used - target.par).coerceAtLeast(0)).coerceAtLeast(1)
        val fresh = (earned - stars(level)).coerceAtLeast(0)
        if (fresh > 0) {
            prefs.edit().putInt("stars${target.id}", earned).apply()
            coins += fresh * COINS_PER_STAR
        }
        if (page != Page.NONE) return // the player opened the menu before the dust settled
        showResult(if (won) R.string.cleared else R.string.failed) {
            if (won) addView(starLine(earned, 44f))
            addView(note(if (won) getString(R.string.shots_used, used, target.par) else getString(R.string.survivors, game.sim.enemiesLeft)))
            if (fresh > 0) addView(text(getString(R.string.coins_gain, fresh * COINS_PER_STAR), 15f, YELLOW))
            val hasNext = level < Levels.all.lastIndex
            if (won && hasNext) addView(button(getString(R.string.next), YELLOW, GameView.INK) { play(level + 1) }, wide())
            if (won && !hasNext) addView(text(getString(R.string.all_done), 16f, YELLOW))
            addView(button(getString(R.string.retry), if (won) QUIET else YELLOW, if (won) Color.WHITE else GameView.INK) { play(level) }, wide())
            addView(button(getString(R.string.levels), QUIET, Color.WHITE) { showLevels() }, wide())
        }
    }

    // ---- Endless run ----

    private val builder = Executors.newSingleThreadExecutor { Thread(it, "stages").apply { priority = Thread.MIN_PRIORITY; isDaemon = true } }
    /** Raised to cancel whatever is being built. */
    @Volatile private var job = 0
    private var buildingStage = 0
    private var ready: Pair<Int, String>? = null
    private var waiting = false

    /** Starts building [stage] in the background, unless it is built or on its way. */
    private fun prepare(r: Run, stage: Int) {
        if (ready?.first == stage || buildingStage == stage) return
        val mine = ++job
        buildingStage = stage
        ready = null
        val kit = r.kit + owned
        builder.execute {
            val map = Run.build(r.seed, stage, kit) { job != mine } ?: return@execute
            runOnUiThread {
                if (job != mine) return@runOnUiThread
                buildingStage = 0
                ready = stage to map
                if (waiting) enterStage()
            }
        }
    }

    private fun newRun() {
        job++
        buildingStage = 0
        ready = null
        runLive = false
        run = Run(System.currentTimeMillis() and 0xFFFFFFF)
        saveRun()
        showShop()
    }

    private fun continueRun() {
        val r = run ?: return newRun()
        when {
            r.shopping -> showShop()
            runLive && game.sim.status == Status.PLAYING -> { hidePages(); game.interactive = true }
            else -> enterStage()
        }
    }

    private fun enterStage() {
        val r = run ?: return
        if (r.map == null && ready?.first == r.stage) r.map = ready?.second
        val map = r.map
        if (map == null) {
            // Not built yet: show a notice, and come back here when it is.
            waiting = true
            prepare(r, r.stage)
            showResult(null) { addView(text(getString(R.string.building), 18f, Color.WHITE)) }
            return
        }
        waiting = false
        r.leaveShop()
        saveRun()
        level = -1
        runLive = true
        val kit = r.kit + owned
        enter(Level("", Run.SHOTS + kit.shots, 1, map), kit, (r.stage - 1) / 5)
        title.text = getString(if (Run.elite(r.stage)) R.string.stage_elite else R.string.stage, r.stage)
        restart.visibility = View.GONE
        status.visibility = View.VISIBLE
        status.text = getString(R.string.run_status, r.hearts, r.scrap)
        prepare(r, r.stage + 1)
    }

    private fun finishStage(won: Boolean) {
        val r = run ?: return
        if (won) {
            val gain = r.win(Generator.enemies(r.map.orEmpty()), game.sim.shotsLeft)
            runLive = false
            saveRun()
            if (page != Page.NONE) return
            showResult(R.string.cleared) {
                addView(note(getString(R.string.stage_cleared, r.cleared)))
                addView(text(getString(R.string.scrap_gain, gain), 18f, YELLOW))
                addView(button(getString(R.string.to_shop), YELLOW, GameView.INK) { showShop() }, wide())
            }
            return
        }
        r.lose()
        status.text = getString(R.string.run_status, r.hearts, r.scrap)
        runLive = false
        if (r.over) return endRun(r)
        saveRun()
        if (page != Page.NONE) return
        showResult(R.string.failed) {
            addView(note(getString(R.string.heart_lost, r.hearts)))
            addView(button(getString(R.string.retry), YELLOW, GameView.INK) { enterStage() }, wide())
        }
    }

    private fun endRun(r: Run) {
        val best = r.cleared > prefs.getInt("bestRun", 0)
        if (best) prefs.edit().putInt("bestRun", r.cleared).apply()
        coins += r.coins
        run = null
        runLive = false
        job++
        buildingStage = 0
        saveRun()
        hidePages()
        showResult(R.string.run_over) {
            addView(note(getString(R.string.run_over_info, r.cleared, r.coins)))
            if (best) addView(text(getString(R.string.new_best), 18f, YELLOW))
            addView(button(getString(R.string.run_new), YELLOW, GameView.INK) { newRun() }, wide())
            addView(button(getString(R.string.workshop), QUIET, Color.WHITE) { showWorkshop() }, wide())
            addView(button(getString(R.string.menu), QUIET, Color.WHITE) { showHome() }, wide())
        }
    }

    // ---- Pages ----

    private fun hidePages() {
        page = Page.NONE
        menu.visibility = View.GONE
        result.visibility = View.GONE
        hud.visibility = View.VISIBLE
    }

    private fun enter(l: Level, kit: Kit, scenery: Int) {
        game.start(l, kit.mods, kit.sight, scenery)
        game.interactive = true
        hidePages()
        help.visibility = if (l.help == 0) View.GONE else View.VISIBLE
        if (l.help != 0) help.setText(l.help)
        showWeapons()
    }

    /** Something to look at behind the menus. */
    private fun backdrop() {
        val i = firstUnsolved()
        level = -1
        game.start(Levels.all[i], Mods(), 42, i / 5)
    }

    private fun open(p: Page, solid: Boolean = false, fill: LinearLayout.() -> Unit) {
        val same = page == p
        val y = menu.scrollY
        page = p
        waiting = false
        game.interactive = false
        hud.visibility = View.GONE
        result.visibility = View.GONE
        menu.setBackgroundColor(if (solid) 0xFF241B3A.toInt() else 0xD9241B3A.toInt())
        val body = column().apply { setPadding(dp(16), dp(28), dp(16), dp(28)); fill() }
        menu.removeAllViews()
        menu.addView(body)
        menu.visibility = View.VISIBLE
        menu.post { menu.scrollTo(0, if (same) y else 0) }
    }

    private fun showHome() = open(Page.HOME) {
        addView(text(getString(R.string.app_name), 40f, YELLOW, black))
        addView(text(getString(R.string.tagline), 16f, SOFT).apply { setPadding(0, dp(4), 0, dp(28)) })
        val done = Levels.all.indices.count { stars(it) > 0 }
        addView(big(R.string.campaign, getString(R.string.campaign_info, done, Levels.all.size), PANEL) { showLevels() }, card())
        val r = run
        val best = prefs.getInt("bestRun", 0)
        if (r == null) {
            val info = if (best == 0) getString(R.string.run_first) else getString(R.string.run_info, best)
            addView(big(R.string.run_new, info, PANEL) { newRun() }, card())
        } else {
            addView(big(R.string.run_continue, getString(R.string.run_info_saved, r.stage, r.hearts), PANEL) { continueRun() }, card())
        }
        addView(big(R.string.workshop, getString(R.string.workshop_info, coins), PANEL) { showWorkshop() }, card())
        if (r != null) addView(button(getString(R.string.run_restart), QUIET, Color.WHITE) {
            AlertDialog.Builder(this@MainActivity).setMessage(R.string.run_restart_ask)
                .setPositiveButton(R.string.run_restart) { _, _ -> run?.let(::endRun) }
                .setNegativeButton(R.string.cancel, null).show()
        }, LinearLayout.LayoutParams(dp(180), dp(48)).apply { topMargin = dp(12) })
        val mute = button(getString(if (sound.on) R.string.sound_on else R.string.sound_off), QUIET, Color.WHITE) {}
        mute.setOnClickListener {
            sound.on = !sound.on
            prefs.edit().putBoolean("sound", sound.on).apply()
            mute.setText(if (sound.on) R.string.sound_on else R.string.sound_off)
        }
        addView(mute, LinearLayout.LayoutParams(dp(180), dp(48)).apply { topMargin = dp(12) })
    }

    private fun showLevels() {
        val next = firstUnsolved()
        var nextTile: View? = null
        open(Page.LEVELS, solid = true) {
            gravity = Gravity.CENTER_HORIZONTAL
            addView(heading(R.string.campaign, null))
            for (chapter in Levels.all.indices.chunked(20)) {
                addView(text(getString(R.string.level_range, chapter.first() + 1, chapter.last() + 1), 16f, SOFT).apply { setPadding(0, dp(20), 0, dp(8)) })
                for (row in chapter.chunked(4)) {
                    val line = LinearLayout(context)
                    line.gravity = Gravity.CENTER
                    for (i in row) {
                        val tile = levelTile(i, i == next)
                        if (i == next) nextTile = line
                        line.addView(tile, LinearLayout.LayoutParams(dp(76), dp(80)).apply { setMargins(dp(4), dp(4), dp(4), dp(4)) })
                    }
                    addView(line)
                }
            }
        }
        menu.post { nextTile?.let { menu.scrollTo(0, (it.top - menu.height / 2).coerceAtLeast(0)) } }
    }

    private fun levelTile(i: Int, next: Boolean): View {
        val open = unlocked(i)
        val tile = column()
        tile.background = pressable(if (next && open) YELLOW else if (open) PANEL else 0xFF2E2449.toInt(), 14)
        val color = if (next && open) GameView.INK else if (open) Color.WHITE else 0xFF9A8FBD.toInt()
        tile.addView(text("${i + 1}", 24f, color, black))
        if (stars(i) > 0) tile.addView(starLine(stars(i), 15f))
        tile.contentDescription = getString(R.string.numbered, i + 1, Levels.all[i].name)
        tile.isEnabled = open
        if (open) tile.setOnClickListener { play(i) }
        return tile
    }

    private fun showWorkshop() {
        open(Page.WORKSHOP, solid = true) {
            addView(heading(R.string.workshop, getString(R.string.workshop_info, coins)))
            addView(text(getString(R.string.workshop_help), 15f, SOFT).apply { setPadding(0, dp(8), 0, dp(12)) })
            for (u in Upgrade.entries.filter { it.workshopMax > 0 }) {
                val have = owned[u]
                val price = u.workshopPrice(have)
                val full = have >= u.workshopMax
                addView(offer(u, getString(R.string.owned, have, u.workshopMax),
                    if (full) getString(R.string.maxed) else "$price", !full && coins >= price) {
                    if (coins >= price && owned[u] == have) {
                        coins -= price
                        owned += u
                        prefs.edit().putString("workshop", owned.save()).apply()
                        showWorkshop()
                    }
                }, card())
            }
        }
    }

    private fun showShop() {
        val r = run ?: return showHome()
        prepare(r, r.stage)
        open(Page.SHOP, solid = true) {
            addView(heading(R.string.shop, getString(R.string.scrap, r.scrap)))
            addView(text(getString(R.string.shop_info, r.stage, r.hearts), 15f, SOFT).apply { setPadding(0, dp(8), 0, dp(12)) })
            r.offers.forEachIndexed { slot, u ->
                if (u == null) {
                    addView(text(getString(R.string.sold), 16f, 0xFF9A8FBD.toInt()).apply { background = shape(0xFF2E2449.toInt(), 16) }, card())
                    return@forEachIndexed
                }
                val price = u.runPrice(r.kit[u])
                val have = if (u == Upgrade.HEART) "" else getString(R.string.owned, r.kit[u], u.max)
                addView(offer(u, have, "$price", r.scrap >= price) {
                    if (r.buy(slot)) { saveRun(); showShop() }
                }, card())
            }
            val canReroll = r.scrap >= r.rerollPrice
            addView(button(getString(R.string.reroll, r.rerollPrice), QUIET, Color.WHITE) {
                if (r.reroll()) { saveRun(); showShop() }
            }.apply { isEnabled = canReroll; alpha = if (canReroll) 1f else 0.4f }, wide())
            addView(button(getString(R.string.go, r.stage), YELLOW, GameView.INK) { enterStage() }, wide())
        }
    }

    private fun showResult(heading: Int?, fill: LinearLayout.() -> Unit) {
        game.interactive = false
        val card = column().apply {
            setPadding(dp(28), dp(24), dp(28), dp(24))
            background = shape(PANEL, 20)
            isClickable = true
            if (heading != null) addView(text(getString(heading), 28f, Color.WHITE, black))
            fill()
        }
        result.removeAllViews()
        result.addView(card, FrameLayout.LayoutParams(dp(300), WRAP_CONTENT, Gravity.CENTER))
        result.visibility = View.VISIBLE
        result.alpha = 0f
        result.animate().alpha(1f).setDuration(220).start()
    }

    // ---- HUD ----

    private fun buildHud() {
        val top = LinearLayout(this)
        top.gravity = Gravity.CENTER_VERTICAL
        top.setPadding(dp(10), dp(10), dp(10), 0)
        top.addView(button(getString(R.string.menu), GLASS, Color.WHITE) { showHome() }, LinearLayout.LayoutParams(dp(84), dp(48)))
        title = text("", 17f, Color.WHITE, black)
        title.setShadowLayer(dp(2).toFloat(), 0f, dp(1).toFloat(), 0x99000000.toInt())
        top.addView(title, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        restart = button(getString(R.string.restart), GLASS, Color.WHITE) { play(level) }
        restart.setPadding(0, 0, 0, 0)
        top.addView(restart, LinearLayout.LayoutParams(dp(84), dp(48)))
        status = text("", 14f, Color.WHITE, Typeface.DEFAULT_BOLD)
        status.background = shape(GLASS, 14)
        top.addView(status, LinearLayout.LayoutParams(dp(84), dp(48)))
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
            weapons.addView(b, LinearLayout.LayoutParams(dp(78), dp(68)).apply { setMargins(dp(4), 0, dp(4), 0) })
        }
    }

    // ---- Small view helpers ----

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
    private fun wide() = LinearLayout.LayoutParams(MATCH_PARENT, dp(50)).apply { topMargin = dp(8) }
    private fun card() = LinearLayout.LayoutParams(MATCH_PARENT, dp(84)).apply { topMargin = dp(10) }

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

    private fun note(s: String) = text(s, 15f, SOFT).apply { setPadding(0, dp(6), 0, dp(12)) }

    /** Page title with a Back button on the left and an optional amount on the right. */
    private fun heading(name: Int, amount: String?): View {
        val row = LinearLayout(this)
        row.gravity = Gravity.CENTER_VERTICAL
        row.addView(button(getString(R.string.back), QUIET, Color.WHITE) { showHome() }, LinearLayout.LayoutParams(dp(84), dp(48)))
        row.addView(text(getString(name), 24f, Color.WHITE, black), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        row.addView(text(amount.orEmpty(), 15f, YELLOW, Typeface.DEFAULT_BOLD), LinearLayout.LayoutParams(dp(84), WRAP_CONTENT))
        return row
    }

    private fun big(name: Int, info: String, color: Int, action: () -> Unit) = column().apply {
        background = pressable(color, 16)
        addView(text(getString(name), 21f, Color.WHITE, black))
        addView(text(info, 14f, SOFT))
        setOnClickListener { action() }
    }

    /** One upgrade for sale. */
    private fun offer(u: Upgrade, have: String, price: String, affordable: Boolean, action: () -> Unit): View {
        val row = LinearLayout(this)
        row.gravity = Gravity.CENTER_VERTICAL
        row.background = pressable(PANEL, 16)
        row.setPadding(dp(16), dp(8), dp(12), dp(8))
        val words = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        for (t in listOf(text(getString(u.title), 17f, Color.WHITE, Typeface.DEFAULT_BOLD), text(getString(u.detail), 13f, SOFT), text(have, 12f, SOFT))) {
            t.gravity = Gravity.START
            if (t.text.isNotEmpty()) words.addView(t)
        }
        row.addView(words, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        row.addView(text(price, if (price.length > 5) 12f else 18f, if (affordable) GameView.INK else SOFT, Typeface.DEFAULT_BOLD).apply {
            background = shape(if (affordable) YELLOW else 0xFF3B3059.toInt(), 12)
        }, LinearLayout.LayoutParams(dp(72), dp(44)))
        row.isEnabled = affordable
        if (affordable) row.setOnClickListener { action() }
        return row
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
        setPadding(dp(6), 0, dp(6), 0)
        setOnClickListener { action() }
    }

    private companion object {
        const val COINS_PER_STAR = 10
        const val YELLOW = 0xFFFFC93C.toInt()
        const val PANEL = 0xFF4A3B7C.toInt()
        const val QUIET = 0xFF5E4F92.toInt()
        const val SOFT = 0xFFD9D0F2.toInt()
        const val GLASS = 0x66120D22
    }
}
