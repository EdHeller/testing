package io.rocketruckus.game

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Shader
import android.os.SystemClock
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import kotlin.math.PI
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.sin
import kotlin.random.Random

/** Runs a [Sim] in real time, draws it, and turns drags into shots. */
class GameView(context: Context, private val sound: Sound) : View(context) {
    /** Called when ammunition or weapon choice changes. */
    var onShot: () -> Unit = {}
    /** Called once when the level is decided. */
    var onFinished: (won: Boolean) -> Unit = {}

    var weapon = Weapon.ROCKET
    var sim = Sim(Levels.all[0])
        private set
    /** When false the scene still moves but shots are ignored. */
    var interactive = false
    private var reported = false
    private var sight = 42
    private var theme = THEMES[0]

    // World to screen
    private var scale = 1f
    private var left = 0f
    private var groundY = 0f
    /** Space kept clear at the bottom for the weapon buttons, in pixels. */
    var footer = 0
        set(value) { field = value; measureWorld() }

    // Aiming
    private var pointer = -1
    private var downX = 0f
    private var downY = 0f
    private var aiming = false
    private var angle = 0.6f
    private var power = 0f
    private var recoil = 0f

    // Time
    private var lastFrame = 0L
    private var owed = 0f
    private var running = false
    private var slowFor = 0f

    // Effects
    private class Puff(var x: Float, var y: Float, var vx: Float, var vy: Float, val size: Float, val life: Float, val color: Int, val grow: Float, val fall: Float) {
        var age = 0f
    }
    private class Flash(val x: Float, val y: Float, val r: Float) { var age = 0f }
    private val puffs = ArrayList<Puff>()
    private val flashes = ArrayList<Flash>()
    private var shake = 0f

    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
        color = INK
    }
    private val sky = Paint()
    private val hillFar = Path()
    private val hillNear = Path()
    private val path = Path()

    init { contentDescription = context.getString(R.string.app_name) }

    /** [scenery] picks the background; [sight] is how many ticks of flight the aiming dots show. */
    fun start(level: Level, mods: Mods, sight: Int, scenery: Int) {
        sim = Sim(level, mods)
        this.sight = sight
        weapon = Weapon.entries.first { it.name[0] == sim.level.shots[0] }
        theme = THEMES[scenery % THEMES.size]
        reported = false
        aiming = false
        pointer = -1
        angle = 0.5f
        power = 0f
        puffs.clear()
        flashes.clear()
        shake = 0f
        slowFor = 0f
        owed = 0f
        measureWorld()
    }

    fun resume() {
        running = true
        lastFrame = SystemClock.uptimeMillis()
        invalidate()
    }

    fun pause() {
        running = false
        aiming = false
        pointer = -1
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) = measureWorld()

    private fun measureWorld() {
        if (width == 0 || height == 0) return
        val w = width.toFloat()
        val h = height.toFloat()
        scale = min(w / 12.2f, (h - footer) / 13.5f)
        left = (w - 12 * scale) / 2
        groundY = h - footer
        if (EDGES != null) sim.edges = Edges(-left / scale, (w - left) / scale, groundY / scale)
        sky.shader = LinearGradient(0f, 0f, 0f, groundY, theme.skyTop, theme.skyLow, Shader.TileMode.CLAMP)
        hills(hillFar, 4.2f, 1.1f, 0.55f, 0.4f)
        hills(hillNear, 2.2f, 0.8f, 0.8f, 2.1f)
        invalidate()
    }

    private fun hills(p: Path, base: Float, swing: Float, rate: Float, offset: Float) {
        p.reset()
        p.moveTo(0f, groundY)
        var x = 0f
        while (x <= width + 20) {
            val u = x / scale * rate + offset
            p.lineTo(x, groundY - (base + swing * sin(u) + swing * 0.4f * sin(u * 2.3f + 1)) * scale)
            x += 12
        }
        p.lineTo(width + 20f, groundY)
        p.close()
    }

    // ---- Input ----

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                if (!interactive) return false
                pointer = e.getPointerId(0)
                downX = e.x
                downY = e.y
            }
            MotionEvent.ACTION_MOVE -> {
                val i = e.findPointerIndex(pointer)
                if (i < 0) return true
                val dx = downX - e.getX(i)
                val dy = e.getY(i) - downY
                val pull = hypot(dx, dy) / (width * 0.38f)
                aiming = pull > 0.08f && sim.canAim()
                if (aiming) {
                    angle = atan2(dy, dx)
                    power = pull.coerceIn(0.05f, 1f)
                }
            }
            MotionEvent.ACTION_UP -> {
                if (aiming && interactive && sim.fire(weapon, angle, power)) {
                    recoil = 1f
                    if ((sim.ammo[weapon] ?: 0) == 0) {
                        weapon = Weapon.entries.firstOrNull { (sim.ammo[it] ?: 0) > 0 } ?: weapon
                    }
                    onShot()
                }
                aiming = false
                pointer = -1
            }
            MotionEvent.ACTION_CANCEL -> { aiming = false; pointer = -1 }
            MotionEvent.ACTION_POINTER_UP -> if (e.getPointerId(e.actionIndex) == pointer) { aiming = false; pointer = -1 }
        }
        return true
    }

    private fun Sim.canAim() = status == Status.PLAYING && enemiesLeft > 0 && (ammo[weapon] ?: 0) > 0

    // ---- Time ----

    private fun advance() {
        val now = SystemClock.uptimeMillis()
        val frame = ((now - lastFrame) / 1000f).coerceIn(0f, 0.05f)
        lastFrame = now
        owed += frame
        while (owed >= Sim.DT * 0.95f) {
            owed -= Sim.DT
            val before = sim.enemiesLeft
            val slow = slowFor > 0
            if (slow) slowFor -= Sim.DT
            sim.step(if (slow) 0.3f else 1f)
            // The last enemy goes down in slow motion.
            if (before > 0 && sim.enemiesLeft == 0) slowFor = 0.9f
            react()
        }
        owed = owed.coerceAtLeast(0f)
        val fx = if (slowFor > 0) frame * 0.4f else frame
        for (p in puffs) {
            p.age += fx
            p.x += p.vx * fx
            p.y += p.vy * fx
            p.vy -= p.fall * fx
            p.vx *= 1 - 1.5f * fx
        }
        puffs.removeAll { it.age >= it.life }
        for (f in flashes) f.age += fx
        flashes.removeAll { it.age > 0.35f }
        for (t in sim.things) if (t.kind == Kind.SHOT && !t.body.type.equals(org.jbox2d.dynamics.BodyType.STATIC) && Random.nextFloat() < 0.8f) {
            puff(t.x, t.y, 0.4f, 0.09f, 0.45f, 0xFFFFFFFF.toInt(), 1.6f, 0f)
        }
        shake = (shake - frame * 2.2f).coerceAtLeast(0f)
        recoil = (recoil - frame * 5f).coerceAtLeast(0f)
        if (sim.status != Status.PLAYING && !reported) {
            reported = true
            val won = sim.status == Status.WON
            sound.play(if (won) Clip.WIN else Clip.LOSE)
            post { onFinished(won) }
        }
    }

    private fun puff(x: Float, y: Float, speed: Float, size: Float, life: Float, color: Int, grow: Float, fall: Float) {
        if (puffs.size > 260) return
        val a = Random.nextFloat() * 2 * PI.toFloat()
        val v = speed * (0.3f + 0.7f * Random.nextFloat())
        puffs.add(Puff(x, y, cos(a) * v, sin(a) * v, size * (0.6f + 0.8f * Random.nextFloat()), life * (0.6f + 0.5f * Random.nextFloat()), color, grow, fall))
    }

    private fun react() {
        for (e in sim.events) when (e.cue) {
            Cue.LAUNCH -> {
                sound.play(Clip.LAUNCH)
                repeat(6) { puff(e.x, e.y, 1.6f, 0.16f, 0.4f, 0xFFFFFFFF.toInt(), 1.5f, 0f) }
            }
            Cue.BOOM -> {
                sound.play(Clip.BOOM, 0.5f + e.size * 0.22f, 1.6f - e.size * 0.3f)
                performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
                flashes.add(Flash(e.x, e.y, e.size))
                shake = min(1f, shake + e.size * 0.3f)
                repeat((e.size * 9).toInt()) { puff(e.x, e.y, e.size * 2.6f, e.size * 0.2f, 0.75f, SMOKE[Random.nextInt(SMOKE.size)], 1.3f, -1.2f) }
                repeat((e.size * 8).toInt()) { puff(e.x, e.y, e.size * 7f, 0.07f, 0.6f, FIRE[Random.nextInt(FIRE.size)], -0.8f, 9f) }
            }
            Cue.BREAK_WOOD -> sound.play(Clip.WOOD, 0.8f, 0.8f + Random.nextFloat() * 0.5f)
            Cue.BREAK_STONE -> sound.play(Clip.STONE, 0.9f, 0.8f + Random.nextFloat() * 0.4f)
            Cue.BREAK_GLASS -> {
                sound.play(Clip.GLASS, 0.7f, 0.85f + Random.nextFloat() * 0.4f)
                repeat(6) { puff(e.x, e.y, 3f, 0.05f, 0.5f, 0xFFE8FBFF.toInt(), -0.5f, 9f) }
            }
            Cue.KILL -> {
                sound.play(Clip.KILL, 0.8f, 0.8f + Random.nextFloat() * 0.6f)
                repeat(8) { puff(e.x, e.y, 3.2f, 0.08f, 0.5f, ENEMY, -0.6f, 6f) }
            }
            Cue.VORTEX -> sound.play(Clip.VORTEX)
            Cue.BOUNCE -> sound.play(Clip.TICK, 0.5f)
        }
        sim.events.clear()
    }

    // ---- Drawing ----

    private fun sx(x: Float) = left + x * scale
    private fun sy(y: Float) = groundY - y * scale

    override fun onDraw(c: Canvas) {
        if (running) advance()
        c.drawPaint(sky)
        fill.style = Paint.Style.FILL
        fill.color = theme.sun
        c.drawCircle(width * 0.76f, groundY - 9.2f * scale, 1.1f * scale, fill)
        fill.color = theme.far
        c.drawPath(hillFar, fill)
        fill.color = theme.near
        c.drawPath(hillNear, fill)

        c.save()
        if (shake > 0) {
            val s = shake * shake * scale * 0.22f
            c.translate((Random.nextFloat() - 0.5f) * 2 * s, (Random.nextFloat() - 0.5f) * 2 * s)
        }
        line.strokeWidth = scale * 0.055f
        line.color = INK
        fill.color = theme.ground
        c.drawRect(-60f, groundY, width + 60f, height + 60f, fill)
        fill.color = theme.turf
        c.drawRect(-60f, groundY, width + 60f, groundY + scale * 0.2f, fill)

        for (r in sim.ropes) {
            val end = r.ball.body.getWorldPoint(org.jbox2d.common.Vec2(0f, r.ball.hh))
            line.strokeWidth = scale * 0.13f
            c.drawLine(sx(r.anchorX), sy(r.anchorY), sx(end.x), sy(end.y), line)
            line.strokeWidth = scale * 0.06f
            line.color = 0xFFE9C98F.toInt()
            c.drawLine(sx(r.anchorX), sy(r.anchorY), sx(end.x), sy(end.y), line)
            line.color = INK
            line.strokeWidth = scale * 0.055f
        }
        for (t in sim.things) if (t.kind != Kind.GROUND && t.kind != Kind.PLAYER) drawThing(c, t)
        drawPlayer(c)
        for (p in puffs) {
            val k = p.age / p.life
            fill.color = p.color
            fill.alpha = (230 * (1 - k)).toInt()
            c.drawCircle(sx(p.x), sy(p.y), (p.size * (1 + p.grow * k)).coerceAtLeast(0f) * scale, fill)
        }
        for (f in flashes) {
            val k = f.age / 0.35f
            fill.color = 0xFFFFF3C4.toInt()
            fill.alpha = (255 * (1 - k)).toInt()
            c.drawCircle(sx(f.x), sy(f.y), f.r * scale * (0.45f + 0.35f * k) * (1 - k * 0.4f), fill)
            line.color = 0xFFFFFFFF.toInt()
            line.alpha = (200 * (1 - k)).toInt()
            line.strokeWidth = scale * 0.16f * (1 - k)
            c.drawCircle(sx(f.x), sy(f.y), f.r * scale * (0.35f + 0.65f * k), line)
        }
        fill.alpha = 255
        line.color = INK
        c.restore()
        if (aiming) drawAim(c)
        if (running) postInvalidateOnAnimation()
    }

    private fun drawAim(c: Canvas) {
        val m = sim.muzzle(angle)
        var x = m.x
        var y = m.y
        val v = sim.speed(power)
        var vx = cos(angle) * v
        var vy = sin(angle) * v
        // Only the start of the arc is shown; the rest is skill.
        for (i in 1..sight) {
            vy -= Sim.GRAVITY * Sim.DT
            x += vx * Sim.DT
            y += vy * Sim.DT
            if (y < 0) break
            sim.edges?.let { e ->
                vx = e.turnX(x, vx)
                vy = e.turnY(y, vy)
                x = e.insideX(x)
                y = e.insideY(y)
            }
            if (i % 3 == 0) {
                fill.color = INK
                c.drawCircle(sx(x), sy(y), scale * (0.125f - 0.055f * i / sight), fill)
                fill.color = 0xFFFFFFFF.toInt()
                c.drawCircle(sx(x), sy(y), scale * (0.085f - 0.05f * i / sight), fill)
            }
        }
    }

    private inline fun placed(c: Canvas, t: Thing, draw: () -> Unit) {
        c.save()
        c.translate(sx(t.x), sy(t.y))
        c.rotate(-degrees(t.angle))
        draw()
        c.restore()
    }

    private fun slab(c: Canvas, w: Float, h: Float, color: Int, round: Float = 0.08f) {
        val r = round * scale
        fill.color = color
        c.drawRoundRect(-w, -h, w, h, r, r, fill)
        c.drawRoundRect(-w, -h, w, h, r, r, line)
    }

    private fun drawThing(c: Canvas, t: Thing) = placed(c, t) {
        val inset = line.strokeWidth / 2
        val w = t.hw * scale - inset
        val h = t.hh * scale - inset
        when (t.kind) {
            Kind.STEEL -> {
                slab(c, w, h, STEEL, 0.05f)
                fill.color = 0x40FFFFFF
                c.drawRect(-w + inset, -h + inset, w - inset, -h + inset + scale * 0.09f, fill)
                fill.color = INK
                val n = (t.hw * 2 + 0.1f).toInt().coerceAtLeast(1)
                if (t.hh > 0.3f) for (i in 0 until n) for (s in intArrayOf(-1, 1)) {
                    c.drawCircle((-t.hw + i + 0.5f + s * 0.32f) * scale, s * 0.3f * scale, scale * 0.045f, fill)
                }
            }
            Kind.RAMP -> {
                val k = if (t.rising) 1 else -1
                path.reset()
                path.moveTo(-0.5f * scale * k, 0.5f * scale)
                path.lineTo(0.5f * scale * k, 0.5f * scale)
                path.lineTo(0.5f * scale * k, -0.5f * scale)
                path.close()
                fill.color = STEEL
                c.drawPath(path, fill)
                c.drawPath(path, line)
            }
            Kind.WOOD -> {
                slab(c, w, h, WOOD)
                line.color = 0x66553018
                if (t.hw > 0.4f && t.hh > 0.4f) { // crate
                    val i = scale * 0.13f
                    c.drawRect(-w + i, -h + i, w - i, h - i, line)
                    c.drawLine(-w + i, h - i, w - i, -h + i, line)
                } else if (t.hw > t.hh) c.drawLine(-w + scale * 0.2f, 0f, w - scale * 0.2f, 0f, line)
                else c.drawLine(0f, -h + scale * 0.2f, 0f, h - scale * 0.2f, line)
                line.color = INK
            }
            Kind.STONE -> {
                slab(c, w, h, STONE, 0.14f)
                fill.color = 0x26000000
                c.drawCircle(-w * 0.35f, h * 0.3f, scale * 0.13f, fill)
                c.drawCircle(w * 0.4f, -h * 0.35f, scale * 0.09f, fill)
            }
            Kind.GLASS -> {
                slab(c, w, h, GLASS, 0.05f)
                line.color = 0xB3FFFFFF.toInt()
                val s = min(w, h) * 0.55f
                c.drawLine(-s, s * 0.5f, s * 0.3f, -s, line)
                line.color = INK
            }
            Kind.TNT -> {
                val hot = t.fuse > 0
                slab(c, w, h, if (hot) 0xFFFFFFFF.toInt() else 0xFFE5383B.toInt(), 0.14f)
                fill.color = 0xFFFFC93C.toInt()
                c.drawRect(-w + inset, -h * 0.35f, w - inset, h * 0.35f, fill)
                fill.color = INK // lightning bolt
                path.reset()
                path.moveTo(scale * 0.05f, -h * 0.3f)
                path.lineTo(-scale * 0.11f, h * 0.06f)
                path.lineTo(0f, h * 0.06f)
                path.lineTo(-scale * 0.05f, h * 0.3f)
                path.lineTo(scale * 0.11f, -h * 0.06f)
                path.lineTo(0f, -h * 0.06f)
                path.close()
                c.drawPath(path, fill)
            }
            Kind.BOULDER, Kind.IRON -> {
                fill.color = if (t.kind == Kind.IRON) 0xFF4B4E69.toInt() else STONE
                c.drawCircle(0f, 0f, w, fill)
                c.drawCircle(0f, 0f, w, line)
                fill.color = 0x40FFFFFF
                c.drawCircle(-w * 0.35f, -w * 0.35f, w * 0.22f, fill)
                fill.color = 0x26000000
                c.drawCircle(w * 0.3f, w * 0.35f, w * 0.2f, fill)
            }
            Kind.ENEMY -> drawEnemy(c, ENEMY)
            Kind.BRUTE -> {
                c.scale(1.2f, 1.08f)
                drawEnemy(c, BRUTE)
                fill.color = STEEL // helmet
                val r = 0.19f * scale
                c.drawArc(-r, -0.29f * scale - r, r, -0.29f * scale + r, 180f, 180f, true, fill)
                c.drawArc(-r, -0.29f * scale - r, r, -0.29f * scale + r, 180f, 180f, true, line)
            }
            Kind.FLOATER -> {
                val top = -0.46f * scale
                c.drawLine(0f, top, 0f, top - 0.3f * scale, line)
                fill.color = 0xFFFF6FA3.toInt()
                c.drawOval(-0.3f * scale, top - 0.95f * scale, 0.3f * scale, top - 0.25f * scale, fill)
                c.drawOval(-0.3f * scale, top - 0.95f * scale, 0.3f * scale, top - 0.25f * scale, line)
                fill.color = 0x66FFFFFF
                c.drawCircle(-0.1f * scale, top - 0.72f * scale, 0.07f * scale, fill)
                drawEnemy(c, ENEMY)
            }
            Kind.HEAD -> head(c, 0f, 0f, dead = true, r = t.hw * scale)
            Kind.LIMB -> slab(c, w, h, DEAD, 0.06f)
            Kind.CHIP -> {
                val k = ((t.life - t.age) / 0.5f).coerceIn(0f, 1f)
                slab(c, w * k, h * k, when (t.look) {
                    Kind.GLASS -> GLASS
                    Kind.STONE -> STONE
                    else -> WOOD
                }, 0.04f)
            }
            Kind.SHOT, Kind.BOMBLET -> drawShot(c, t)
            Kind.GROUND, Kind.PLAYER -> {}
        }
    }

    private fun head(c: Canvas, x: Float, y: Float, dead: Boolean, skin: Int = DEAD, r: Float = 0.17f * scale) {
        fill.color = skin
        c.drawCircle(x, y, r, fill)
        c.drawCircle(x, y, r, line)
        fill.color = INK
        for (s in intArrayOf(-1, 1)) {
            val ex = x + s * r * 0.4f
            if (dead) {
                val q = r * 0.2f
                val old = line.strokeWidth
                line.strokeWidth = scale * 0.035f
                c.drawLine(ex - q, y - q, ex + q, y + q, line)
                c.drawLine(ex - q, y + q, ex + q, y - q, line)
                line.strokeWidth = old
            } else {
                c.drawCircle(ex, y + r * 0.05f, r * 0.17f, fill)
                c.drawLine(ex - s * r * 0.25f, y - r * 0.2f, ex + s * r * 0.3f, y - r * 0.5f, line)
            }
        }
    }

    private fun drawEnemy(c: Canvas, skin: Int) {
        val s = scale
        // Same proportions as the ragdoll in Sim, so the switch is seamless.
        fun part(x: Float, y: Float, hw: Float, hh: Float) {
            c.save()
            c.translate(x * s, -y * s)
            slab(c, hw * s, hh * s, skin, 0.06f)
            c.restore()
        }
        for (k in intArrayOf(-1, 1)) {
            part(k * 0.17f, -0.02f, 0.05f, 0.14f)
            part(k * 0.08f, -0.32f, 0.06f, 0.14f)
        }
        part(0f, -0.03f, 0.13f, 0.17f)
        head(c, 0f, -0.29f * s, dead = false, skin = skin)
    }

    private fun drawShot(c: Canvas, t: Thing) {
        val s = scale
        if (t.kind == Kind.BOMBLET) {
            fill.color = CLUSTER
            c.drawCircle(0f, 0f, 0.1f * s, fill)
            c.drawCircle(0f, 0f, 0.1f * s, line)
            return
        }
        if (t.weapon == Weapon.VORTEX && t.fuse > 0) {
            // Spinning rings while it pulls.
            val spin = t.age * 9
            for (i in 0..2) {
                val r = (0.45f + i * 0.5f + 0.1f * sin(spin + i)) * s
                line.color = VORTEX
                line.alpha = 230 - i * 65
                line.strokeWidth = s * (0.14f - i * 0.03f)
                val from = degrees(spin * (1.4f - i * 0.3f)) % 360
                c.drawArc(-r, -r, r, r, from, 110f, false, line)
                c.drawArc(-r, -r, r, r, from + 180, 110f, false, line)
            }
            line.color = INK
            line.strokeWidth = s * 0.055f
            fill.color = INK
            c.drawCircle(0f, 0f, 0.28f * s, fill)
            return
        }
        c.rotate(degrees(t.angle)) // undo spin; rockets point where they fly
        if (t.weapon == Weapon.GRENADE) {
            c.rotate(-degrees(t.angle))
            val blink = t.fuse in 0f..0.7f && (t.fuse * 12).toInt() % 2 == 0
            fill.color = if (blink) 0xFFFFFFFF.toInt() else GRENADE
            c.drawCircle(0f, 0f, 0.17f * s, fill)
            c.drawCircle(0f, 0f, 0.17f * s, line)
            fill.color = INK
            c.drawRect(-0.06f * s, -0.25f * s, 0.06f * s, -0.15f * s, fill)
        } else {
            val v = t.body.linearVelocity
            c.rotate(-degrees(atan2(v.y, v.x)))
            missile(c, colorOf(t.weapon), s)
        }
    }

    private fun missile(c: Canvas, color: Int, s: Float) {
        path.reset()
        path.moveTo(0.3f * s, 0f)
        path.quadTo(0.14f * s, -0.15f * s, -0.2f * s, -0.11f * s)
        path.lineTo(-0.32f * s, -0.2f * s)
        path.lineTo(-0.26f * s, 0f)
        path.lineTo(-0.32f * s, 0.2f * s)
        path.lineTo(-0.2f * s, 0.11f * s)
        path.quadTo(0.14f * s, 0.15f * s, 0.3f * s, 0f)
        path.close()
        fill.color = color
        c.drawPath(path, fill)
        c.drawPath(path, line)
    }

    private fun drawPlayer(c: Canvas) {
        val s = scale
        c.save()
        c.translate(sx(sim.playerX), sy(sim.playerY))
        val away = if (cos(angle) >= 0) 1f else -1f
        fun part(x: Float, y: Float, hw: Float, hh: Float, color: Int, round: Float = 0.07f) {
            c.save()
            c.translate(x * s, -y * s)
            slab(c, hw * s, hh * s, color, round)
            c.restore()
        }
        part(-0.1f, 0.15f, 0.08f, 0.15f, 0xFF2D3561.toInt())
        part(0.1f, 0.15f, 0.08f, 0.15f, 0xFF2D3561.toInt())
        part(0f, 0.43f, 0.19f, 0.2f, 0xFFFF8C42.toInt())
        // Head with aviator goggles and a trailing scarf
        fill.color = 0xFFE5484D.toInt()
        path.reset()
        val wave = sin(SystemClock.uptimeMillis() / 160f) * 0.05f
        path.moveTo(0f, -0.62f * s)
        path.lineTo(-away * 0.55f * s, (-0.72f + wave) * s)
        path.lineTo(-away * 0.5f * s, (-0.55f + wave) * s)
        path.lineTo(0f, -0.52f * s)
        path.close()
        c.drawPath(path, fill)
        c.drawPath(path, line)
        fill.color = 0xFFFFD9B3.toInt()
        c.drawCircle(0f, -0.82f * s, 0.23f * s, fill)
        c.drawCircle(0f, -0.82f * s, 0.23f * s, line)
        fill.color = 0xFF7A4A2B.toInt()
        c.drawArc(-0.23f * s, -1.05f * s, 0.23f * s, -0.59f * s, 180f, 180f, true, fill)
        c.drawArc(-0.23f * s, -1.05f * s, 0.23f * s, -0.59f * s, 180f, 180f, false, line)
        fill.color = GLASS
        c.drawCircle(away * 0.1f * s, -0.82f * s, 0.095f * s, fill)
        c.drawCircle(away * 0.1f * s, -0.82f * s, 0.095f * s, line)
        // Launcher
        c.translate(0f, -0.62f * s)
        c.rotate(-degrees(angle))
        c.translate(-recoil * 0.2f * s, 0f)
        fill.color = colorOf(weapon)
        c.drawRoundRect(-0.42f * s, -0.14f * s, 0.62f * s, 0.14f * s, 0.05f * s, 0.05f * s, fill)
        c.drawRoundRect(-0.42f * s, -0.14f * s, 0.62f * s, 0.14f * s, 0.05f * s, 0.05f * s, line)
        fill.color = INK
        c.drawRoundRect(0.52f * s, -0.2f * s, 0.7f * s, 0.2f * s, 0.05f * s, 0.05f * s, fill)
        fill.color = 0xFFFFD9B3.toInt()
        c.drawCircle(0.08f * s, 0.13f * s, 0.08f * s, fill)
        c.drawCircle(0.08f * s, 0.13f * s, 0.08f * s, line)
        c.restore()
    }

    private class Theme(val skyTop: Int, val skyLow: Int, val sun: Int, val far: Int, val near: Int, val ground: Int, val turf: Int)

    companion object {
        const val INK = 0xFF1E1830.toInt()
        private const val STEEL = 0xFF8D99AE.toInt()
        private const val WOOD = 0xFFD9964F.toInt()
        private const val STONE = 0xFFB9AFA6.toInt()
        private const val GLASS = 0xFFA5E8F5.toInt()
        private const val ENEMY = 0xFF9BE33B.toInt()
        private const val BRUTE = 0xFFFF8A5B.toInt()
        private const val DEAD = 0xFFC9CDBF.toInt()
        private const val GRENADE = 0xFF57B65F.toInt()
        private const val CLUSTER = 0xFFFFC93C.toInt()
        private const val VORTEX = 0xFFB26BFF.toInt()
        private val SMOKE = intArrayOf(0xFF6D6478.toInt(), 0xFF8E8499.toInt(), 0xFFFFB457.toInt(), 0xFFFF7F3F.toInt())
        private val FIRE = intArrayOf(0xFFFFE27A.toInt(), 0xFFFFA62B.toInt(), 0xFFFF5D3A.toInt())

        fun colorOf(w: Weapon) = when (w) {
            Weapon.ROCKET -> 0xFF2BB3A3.toInt()
            Weapon.GRENADE -> GRENADE
            Weapon.CLUSTER -> CLUSTER
            Weapon.VORTEX -> VORTEX
        }

        private val THEMES = arrayOf(
            Theme(0xFF4A3B7C.toInt(), 0xFFFFAE84.toInt(), 0xFFFFE3A8.toInt(), 0xFFB0648A.toInt(), 0xFF7A4378.toInt(), 0xFF3A2650.toInt(), 0xFF6D4A86.toInt()),
            Theme(0xFF4FB4E8.toInt(), 0xFFE3F6F2.toInt(), 0xFFFFF6D0.toInt(), 0xFF9AD3D9.toInt(), 0xFF62B3AE.toInt(), 0xFF2C5A56.toInt(), 0xFF46917A.toInt()),
            Theme(0xFFE8743B.toInt(), 0xFFFFE0A0.toInt(), 0xFFFFF4D6.toInt(), 0xFFE09A5C.toInt(), 0xFFB9683F.toInt(), 0xFF6B3427.toInt(), 0xFF96502F.toInt()),
            Theme(0xFF10153A.toInt(), 0xFF5A4A9C.toInt(), 0xFFEDEBFF.toInt(), 0xFF3B3578.toInt(), 0xFF2A2658.toInt(), 0xFF171433.toInt(), 0xFF3D3873.toInt()),
            Theme(0xFF7FA6C9.toInt(), 0xFFF3F7FB.toInt(), 0xFFFFFFFF.toInt(), 0xFFC3D5E6.toInt(), 0xFF93AFC9.toInt(), 0xFF5B7691.toInt(), 0xFFF5FAFF.toInt()),
            Theme(0xFF1F6F6B.toInt(), 0xFFC9E8A8.toInt(), 0xFFFFF7C2.toInt(), 0xFF4E9C7B.toInt(), 0xFF2F7560.toInt(), 0xFF1D4038.toInt(), 0xFF5BA15A.toInt()),
            Theme(0xFF3A0F2E.toInt(), 0xFFFF6B4A.toInt(), 0xFFFFD28A.toInt(), 0xFF8C2F45.toInt(), 0xFF5E1D3A.toInt(), 0xFF2A0E22.toInt(), 0xFFB23A3A.toInt()),
        )
    }
}
