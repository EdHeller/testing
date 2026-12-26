package io.rocketruckus.game

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin
import org.jbox2d.callbacks.ContactImpulse
import org.jbox2d.callbacks.ContactListener
import org.jbox2d.callbacks.RayCastCallback
import org.jbox2d.collision.Manifold
import org.jbox2d.collision.shapes.CircleShape
import org.jbox2d.collision.shapes.PolygonShape
import org.jbox2d.collision.shapes.Shape
import org.jbox2d.common.Vec2
import org.jbox2d.dynamics.Body
import org.jbox2d.dynamics.BodyDef
import org.jbox2d.dynamics.BodyType
import org.jbox2d.dynamics.FixtureDef
import org.jbox2d.dynamics.World
import org.jbox2d.dynamics.contacts.Contact
import org.jbox2d.dynamics.joints.DistanceJointDef
import org.jbox2d.dynamics.joints.Joint
import org.jbox2d.dynamics.joints.RevoluteJointDef

enum class Kind { GROUND, STEEL, RAMP, PLAYER, WOOD, STONE, GLASS, TNT, BOULDER, IRON, ENEMY, BRUTE, FLOATER, HEAD, LIMB, SHOT, BOMBLET, CHIP }

/** What a physics body represents. [hw] and [hh] are half sizes in metres. */
class Thing(val kind: Kind, val hw: Float, val hh: Float, val look: Kind = kind) {
    lateinit var body: Body
    var weapon = Weapon.ROCKET
    var rising = false // ramps only: true for '/'
    var age = 0f
    var life = Float.MAX_VALUE
    var fuse = -1f
    var touched = false
    var doomed = false
    val isEnemy get() = kind == Kind.ENEMY || kind == Kind.BRUTE || kind == Kind.FLOATER
    val x get() = body.position.x
    val y get() = body.position.y
    val angle get() = body.angle
}

class Rope(val joint: Joint, val anchorX: Float, val anchorY: Float, val ball: Thing)

enum class Cue { LAUNCH, BOOM, BREAK_WOOD, BREAK_STONE, BREAK_GLASS, KILL, VORTEX, BOUNCE }

class Event(val cue: Cue, val x: Float, val y: Float, val size: Float)

enum class Status { PLAYING, WON, LOST }

/** Effects of bought upgrades. The defaults change nothing. */
data class Mods(
    val blast: Float = 1f, // radius of the player's own blasts
    val force: Float = 1f, // how hard those blasts hit
    val speed: Float = 1f, // launch speed
    val shrapnel: Int = 0, // bomblets thrown by rockets and grenades
    val chain: Int = 0, // enemies explode when they go down
    val pierce: Boolean = false, // steel no longer shields
)

/** Where the screen ends, in metres. The player's shots bounce off the sides and the top, and lose some speed. */
class Edges(val left: Float, val right: Float, val top: Float) {
    fun insideX(x: Float) = x.coerceIn(left + SHOT, right - SHOT)
    fun insideY(y: Float) = min(y, top - SHOT)
    /** The speed after a possible bounce at [x]. */
    fun turnX(x: Float, vx: Float) = if (x < left + SHOT && vx < 0 || x > right - SHOT && vx > 0) -vx * KEPT else vx
    fun turnY(y: Float, vy: Float) = if (y > top - SHOT && vy > 0) -vy * KEPT else vy

    private companion object {
        const val SHOT = 0.15f // a shot's radius
        const val KEPT = 0.8f
    }
}

/** One attempt at a level. Metres, seconds, y up, ground at 0. Knows nothing about Android. */
class Sim(val level: Level, val mods: Mods = Mods(), var edges: Edges? = null) {
    companion object {
        const val WIDTH = 12
        const val GRAVITY = 14f
        const val DT = 1f / 60f
        const val THIN = 0.32f
        private const val SOLID = 1
        private const val LOOSE = 2
        private const val MISSILE = 4
    }

    val things = ArrayList<Thing>()
    val ropes = ArrayList<Rope>()
    val events = ArrayList<Event>()
    val ammo = level.shots.groupingBy { c -> Weapon.entries.first { it.name[0] == c } }.eachCount().toMutableMap()
    var status = Status.PLAYING
        private set
    var shotsFired = 0
        private set
    var playerX = 1f
        private set
    var playerY = 0f
        private set
    val enemiesLeft get() = things.count { it.isEnemy && !it.doomed }
    val shotsLeft get() = ammo.values.sum()

    fun speed(power: Float) = (5f + 13f * power) * mods.speed

    private val world = World(Vec2(0f, -GRAVITY))
    private var cooldown = 0f
    private var clearFor = 0f
    private var idleFor = 0f

    init {
        world.setContactListener(Impacts())
        val ground = Thing(Kind.GROUND, 60f, 5f)
        add(ground, box(60f, 5f), 6f, -5f, 0f, friction = 0.8f, fixed = true)
        build(level.map.trimIndent().trim('\n').lines())
    }

    // ---- Building ----

    private fun build(rows: List<String>) {
        rows.forEach { require(it.length == WIDTH) { "${level.name}: '$it'" } }
        val heights = rows.map { r -> if (r.any { it in "=~-" }) THIN else 1f }
        val bottoms = FloatArray(rows.size)
        for (r in rows.indices.reversed()) bottoms[r] = if (r == rows.lastIndex) 0f else bottoms[r + 1] + heights[r + 1]

        for ((r, row) in rows.withIndex()) {
            val bottom = bottoms[r]
            val mid = bottom + heights[r] / 2
            var c = 0
            while (c < WIDTH) {
                val ch = row[c]
                var end = c + 1
                if (ch in "#=~-") while (end < WIDTH && row[end] == ch) end++
                val x = (c + end) / 2f
                val half = (end - c) / 2f
                when (ch) {
                    '#', '-' -> add(Thing(Kind.STEEL, half, heights[r] / 2), box(half, heights[r] / 2), x, mid, 0f, fixed = true)
                    '/', '\\' -> ramp(ch, x, mid)
                    '=' -> block(Kind.WOOD, x, mid, half - 0.02f, THIN / 2, 0.6f)
                    '~' -> block(Kind.GLASS, x, mid, half - 0.02f, THIN / 2, 0.6f)
                    'W' -> block(Kind.WOOD, x, mid, 0.48f, 0.5f, 0.5f)
                    'S' -> block(Kind.STONE, x, mid, 0.48f, 0.5f, 1.6f)
                    'G' -> block(Kind.GLASS, x, mid, 0.3f, 0.5f, 0.6f)
                    'T' -> block(Kind.TNT, x, mid - 0.05f, 0.33f, 0.45f, 0.8f)
                    'O' -> ball(Kind.BOULDER, x, mid - 0.04f, 0.46f, 1.8f)
                    'E' -> add(Thing(Kind.ENEMY, 0.2f, 0.46f), box(0.2f, 0.46f), x, bottom + 0.46f, 1f, friction = 0.7f)
                    'A' -> add(Thing(Kind.BRUTE, 0.27f, 0.49f), box(0.27f, 0.49f), x, bottom + 0.49f, 4.5f, friction = 0.25f).body.angularDamping = 6f
                    'F' -> add(Thing(Kind.FLOATER, 0.2f, 0.46f), box(0.2f, 0.46f), x, mid, 1f).body.apply {
                        gravityScale = 0f
                        linearDamping = 1.2f
                        angularDamping = 3f
                    }
                    'P' -> {
                        playerX = x
                        playerY = bottom
                        add(Thing(Kind.PLAYER, 0.22f, 0.5f), box(0.22f, 0.5f), x, bottom + 0.5f, 0f, fixed = true)
                    }
                    'I' -> if (r == 0 || rows[r - 1][c] != 'I') {
                        var last = r
                        while (last + 1 < rows.size && rows[last + 1][c] == 'I') last++
                        val h = (bottom + heights[r] - bottoms[last]) / 2
                        block(Kind.WOOD, x, bottoms[last] + h, 0.17f, h, 0.7f)
                    }
                    'Q' -> {
                        val above = (r - 1 downTo 0).first { rows[it][c] in "#-" }
                        hang(ball(Kind.IRON, x, mid, 0.42f, 5f), x, bottoms[above])
                    }
                }
                c = end
            }
        }
    }

    private fun ramp(ch: Char, x: Float, y: Float) {
        val corners = if (ch == '/') arrayOf(Vec2(-.5f, -.5f), Vec2(.5f, -.5f), Vec2(.5f, .5f))
        else arrayOf(Vec2(-.5f, -.5f), Vec2(.5f, -.5f), Vec2(-.5f, .5f))
        val t = Thing(Kind.RAMP, 0.5f, 0.5f)
        t.rising = ch == '/'
        add(t, PolygonShape().apply { set(corners, 3) }, x, y, 0f, fixed = true)
    }

    private fun block(kind: Kind, x: Float, y: Float, hw: Float, hh: Float, density: Float) =
        add(Thing(kind, hw, hh), box(hw, hh), x, y, density, friction = 0.7f)

    private fun ball(kind: Kind, x: Float, y: Float, r: Float, density: Float) =
        add(Thing(kind, r, r), circle(r), x, y, density, friction = 0.5f)

    private fun hang(ball: Thing, x: Float, top: Float) {
        // Not RopeJoint: in this JBox2D version it leaks pooled objects until the world crashes.
        val def = DistanceJointDef()
        def.bodyA = things.first { it.kind == Kind.GROUND }.body
        def.bodyB = ball.body
        def.localAnchorA.set(def.bodyA.getLocalPoint(Vec2(x, top)))
        def.localAnchorB.set(0f, ball.hh)
        def.length = top - ball.y - ball.hh
        def.collideConnected = true
        ropes.add(Rope(world.createJoint(def), x, top, ball))
    }

    private fun box(hw: Float, hh: Float) = PolygonShape().apply { setAsBox(hw, hh) }
    private fun circle(r: Float) = CircleShape().apply { m_radius = r }

    private fun add(
        thing: Thing, shape: Shape, x: Float, y: Float, density: Float, friction: Float = 0.6f, bounce: Float = 0.05f,
        angle: Float = 0f, fixed: Boolean = false, category: Int = SOLID, mask: Int = 0xFFFF, group: Int = 0,
        velocity: Vec2? = null, spin: Float = 0f,
    ): Thing {
        val def = BodyDef()
        def.type = if (fixed) BodyType.STATIC else BodyType.DYNAMIC
        def.position.set(x, y)
        def.angle = angle
        def.bullet = category == MISSILE
        def.angularDamping = if (shape is CircleShape) 0.6f else 0.1f
        velocity?.let { def.linearVelocity.set(it) }
        def.angularVelocity = spin
        val fix = FixtureDef()
        fix.shape = shape
        fix.density = density
        fix.friction = friction
        fix.restitution = bounce
        fix.filter.categoryBits = category
        fix.filter.maskBits = mask
        fix.filter.groupIndex = group
        thing.body = world.createBody(def)
        thing.body.createFixture(fix)
        thing.body.userData = thing
        things.add(thing)
        return thing
    }

    // ---- Shooting ----

    fun muzzle(angle: Float) = Vec2(playerX + cos(angle) * 0.8f, playerY + 0.62f + sin(angle) * 0.8f)

    fun canFire(w: Weapon) = status == Status.PLAYING && cooldown <= 0 && enemiesLeft > 0 && (ammo[w] ?: 0) > 0

    fun fire(weapon: Weapon, angle: Float, power: Float): Boolean {
        if (!canFire(weapon)) return false
        ammo[weapon] = ammo.getValue(weapon) - 1
        shotsFired++
        cooldown = 0.35f
        idleFor = 0f
        quiet = 0f
        val m = muzzle(angle)
        val v = speed(power)
        val shot = Thing(Kind.SHOT, 0.15f, 0.15f)
        shot.weapon = weapon
        if (weapon == Weapon.GRENADE) shot.fuse = 2f
        add(shot, circle(0.15f), m.x, m.y, 1f, bounce = 0.5f, category = MISSILE, mask = SOLID,
            velocity = Vec2(cos(angle) * v, sin(angle) * v), spin = if (weapon == Weapon.ROCKET) 0f else -6f)
        cue(Cue.LAUNCH, m.x, m.y)
        return true
    }

    private fun cue(c: Cue, x: Float, y: Float, size: Float = 1f) {
        events.add(Event(c, x, y, size))
    }

    // ---- Stepping ----

    /** Advances one tick. [scale] below 1 gives slow motion. */
    fun step(scale: Float = 1f) = oneAtATime { tick(scale) }

    private var quiet = 0f
    /** Looser than [calm]: resting things can flicker at one tick of gravity (0.23). Anything falling is faster at once. */
    private val still get() = things.none {
        it.kind == Kind.SHOT || it.kind == Kind.BOMBLET || it.fuse > 0 ||
            it.body.type == BodyType.DYNAMIC && (it.body.linearVelocity.length() > 0.3f || abs(it.body.angularVelocity) > 0.3f)
    }

    private fun tick(scale: Float) {
        val dt = DT * scale
        cooldown -= dt
        for (t in things) if (t.kind == Kind.SHOT && t.weapon == Weapon.VORTEX && t.touched) pull(t)
        // Brutes brace themselves, so it takes more than a nudge to topple one.
        for (t in things) if (t.kind == Kind.BRUTE && abs(t.angle) > 0.02f && abs(t.angle) < 0.7f) t.body.applyTorque(-t.angle * 45f)
        // Piles creep ever so slowly, and some would topple while the player thinks. So once everything
        // has been still for a while, it stays put until the next shot, or until some rubble vanishes.
        quiet = if (still) quiet + dt else 0f
        if (quiet < 3f) world.step(dt, 8, 4)
        else for (t in things) if (t.body.type == BodyType.DYNAMIC) {
            t.body.linearVelocity = Vec2()
            t.body.angularVelocity = 0f
        }

        edges?.let { e -> for (t in things) if (t.kind == Kind.SHOT && t.body.type == BodyType.DYNAMIC) bounce(t, e) }

        for (t in things.toList()) {
            t.age += dt
            if (t.fuse > 0) {
                t.fuse -= dt
                if (t.fuse <= 0) t.doomed = true
            }
            when (t.kind) {
                Kind.SHOT -> if (t.touched && t.fuse < 0 && !t.doomed) {
                    if (t.weapon == Weapon.VORTEX) {
                        t.fuse = 1.2f
                        t.body.type = BodyType.STATIC
                        cue(Cue.VORTEX, t.x, t.y)
                    } else t.doomed = true
                }
                Kind.BOMBLET -> if (t.touched && t.age > 0.2f) t.doomed = true
                Kind.ENEMY, Kind.BRUTE, Kind.FLOATER -> if (abs(t.angle) > 1.1f) t.doomed = true
                else -> {}
            }
            if (t.age > t.life || t.body.type == BodyType.DYNAMIC && (t.y < -3 || abs(t.x - 6) > 30)) remove(t)
        }
        // Blasts can doom more things, so keep going until nothing is left to resolve.
        while (true) resolve(things.firstOrNull { it.doomed } ?: break)
        judge(dt)
    }

    private fun bounce(shot: Thing, e: Edges) {
        val v = shot.body.linearVelocity
        val turned = Vec2(e.turnX(shot.x, v.x), e.turnY(shot.y, v.y))
        if (turned.x == v.x && turned.y == v.y) return
        shot.body.setTransform(Vec2(e.insideX(shot.x), e.insideY(shot.y)), shot.angle)
        shot.body.linearVelocity = turned
        cue(Cue.BOUNCE, shot.x, shot.y)
    }

    private fun resolve(t: Thing) {
        val x = t.x
        val y = t.y
        val v = Vec2(t.body.linearVelocity)
        when (t.kind) {
            Kind.SHOT -> {
                remove(t)
                when (t.weapon) {
                    Weapon.ROCKET -> { explode(x, y, 1.6f * mods.blast, true); scatter(x, y, mods.shrapnel) }
                    Weapon.GRENADE -> { explode(x, y, 1.9f * mods.blast, true); scatter(x, y, mods.shrapnel) }
                    Weapon.VORTEX -> explode(x, y, 1.7f * mods.blast, true)
                    Weapon.CLUSTER -> {
                        explode(x, y, 1.1f * mods.blast, true)
                        scatter(x, y, 5)
                    }
                }
            }
            Kind.BOMBLET -> { remove(t); explode(x, y, 1.2f * mods.blast, true) }
            Kind.TNT -> { remove(t); explode(x, y, 2.4f, false) }
            Kind.ENEMY, Kind.BRUTE, Kind.FLOATER -> {
                ragdoll(t, v)
                cue(Cue.KILL, x, y)
                if (mods.chain > 0) explode(x, y, 0.7f + 0.3f * mods.chain, true)
            }
            else -> shatter(t, v)
        }
    }

    private fun scatter(x: Float, y: Float, n: Int) {
        for (i in 0 until n) {
            val side = i - (n - 1) / 2f
            add(
                Thing(Kind.BOMBLET, 0.1f, 0.1f), circle(0.1f), x, y + 0.1f, 1f, category = MISSILE,
                mask = SOLID, velocity = Vec2(side * 1.9f, 6.5f - abs(side)),
            )
        }
    }

    private fun remove(t: Thing) {
        quiet = 0f
        ropes.removeAll { it.ball === t }
        world.destroyBody(t.body)
        things.remove(t)
    }

    /** True when nothing worth waiting for is happening. */
    val calm: Boolean
        get() = things.none {
            it.kind == Kind.SHOT || it.kind == Kind.BOMBLET || it.fuse > 0 ||
                it.kind != Kind.CHIP && it.kind != Kind.LIMB && it.kind != Kind.HEAD &&
                it.body.type == BodyType.DYNAMIC && (it.body.linearVelocity.length() > 0.05f || abs(it.body.angularVelocity) > 0.05f)
        }

    private fun judge(dt: Float) {
        if (status != Status.PLAYING) return
        if (enemiesLeft == 0) {
            clearFor += dt
            if (clearFor > 0.6f) status = Status.WON
            return
        }
        val busy = things.any { it.kind == Kind.SHOT || it.kind == Kind.BOMBLET || it.kind == Kind.TNT && it.fuse > 0 }
        if (shotsLeft > 0 || busy) {
            idleFor = 0f
            return
        }
        idleFor += dt
        val moving = things.any { it.kind != Kind.CHIP && it.body.type == BodyType.DYNAMIC && it.body.linearVelocity.length() > 0.4f }
        if (idleFor > 6f || idleFor > 1.8f && !moving) status = Status.LOST
    }

    // ---- Damage ----

    private fun explode(x: Float, y: Float, radius: Float, mine: Boolean) {
        cue(Cue.BOOM, x, y, radius)
        val centre = Vec2(x, y)
        for (rope in ropes.toList()) {
            val end = rope.ball.body.getWorldPoint(Vec2(0f, rope.ball.hh))
            if (segmentDistance(centre, Vec2(rope.anchorX, rope.anchorY), end) < radius * 0.5f) {
                world.destroyJoint(rope.joint)
                ropes.remove(rope)
                rope.ball.body.isAwake = true
            }
        }
        for (t in things.toList()) {
            if (t.body.type != BodyType.DYNAMIC || t.kind == Kind.SHOT || t.kind == Kind.BOMBLET) continue
            val local = t.body.getLocalPoint(centre)
            local.set(local.x.coerceIn(-t.hw, t.hw), local.y.coerceIn(-t.hh, t.hh))
            val near = t.body.getWorldPoint(local)
            val d = hypot(near.x - x, near.y - y)
            if (d > radius || !(mine && mods.pierce) && shielded(centre, near)) continue
            val force = (1 - d / radius) * if (mine) mods.force else 1f
            val dx = t.x - x
            val dy = t.y - y + 0.35f // lift, so things fly rather than scrape
            val length = max(0.1f, hypot(dx, dy))
            val dv = (2f + 9f * force) * when (t.kind) {
                Kind.STONE, Kind.BOULDER -> 0.6f
                Kind.BRUTE -> 0.35f
                Kind.IRON -> 0.45f
                else -> 1f
            }
            val push = Vec2(dx / length * dv, dy / length * dv).mulLocal(t.body.mass)
            // Push at the nearest corner a little, for some spin.
            val lean = if (t.kind == Kind.BRUTE) 0f else 0.3f
            val at = Vec2(t.x + (near.x - t.x) * lean, t.y + (near.y - t.y) * lean)
            t.body.applyLinearImpulse(push, at)
            when (t.kind) {
                Kind.WOOD -> if (force > 0.4f) t.doomed = true
                Kind.STONE -> if (force > 0.65f) t.doomed = true
                Kind.GLASS -> if (force > 0.05f) t.doomed = true
                Kind.TNT -> if (force > 0.1f && t.fuse < 0) t.fuse = 0.12f
                Kind.ENEMY, Kind.FLOATER -> if (force > 0.15f) t.doomed = true
                Kind.BRUTE -> if (force > 0.5f) t.doomed = true
                else -> {}
            }
        }
    }

    private fun shielded(from: Vec2, to: Vec2): Boolean {
        if (hypot(to.x - from.x, to.y - from.y) < 0.02f) return false
        var blocked = false
        world.raycast(RayCastCallback { fixture, _, _, _ ->
            val kind = (fixture.body.userData as Thing).kind
            if (kind == Kind.STEEL || kind == Kind.RAMP) { blocked = true; 0f } else -1f
        }, from, to)
        return blocked
    }

    private fun pull(vortex: Thing) {
        for (t in things) {
            if (t.body.type != BodyType.DYNAMIC || t === vortex) continue
            val dx = vortex.x - t.x
            val dy = vortex.y - t.y
            val d = hypot(dx, dy)
            if (d > 3.4f || d < 0.05f) continue
            val a = 52f * (1.15f - d / 3.4f) * t.body.mass
            t.body.applyForceToCenter(Vec2(dx / d * a, dy / d * a))
        }
    }

    private fun shatter(t: Thing, v: Vec2) {
        remove(t)
        cue(when (t.kind) {
            Kind.GLASS -> Cue.BREAK_GLASS
            Kind.STONE -> Cue.BREAK_STONE
            else -> Cue.BREAK_WOOD
        }, t.x, t.y, max(t.hw, t.hh))
        // Cut into roughly square pieces.
        val piece = if (t.kind == Kind.GLASS) 0.32f else 0.5f
        val nx = max(1, (t.hw * 2 / piece).toInt())
        val ny = max(1, (t.hh * 2 / piece).toInt())
        val hw = t.hw / nx
        val hh = t.hh / ny
        val c = cos(t.angle)
        val s = sin(t.angle)
        for (i in 0 until nx) for (j in 0 until ny) {
            val lx = -t.hw + hw * (2 * i + 1)
            val ly = -t.hh + hh * (2 * j + 1)
            val chip = Thing(Kind.CHIP, hw * 0.92f, hh * 0.92f, t.kind)
            chip.life = 2.2f + 0.25f * ((i * 3 + j * 5) % 4)
            add(chip, box(chip.hw, chip.hh), t.x + lx * c - ly * s, t.y + lx * s + ly * c, 0.35f, angle = t.angle,
                category = LOOSE, mask = SOLID, velocity = Vec2(v.x + lx * 2, v.y + ly * 2), spin = (i - j) * 2f)
        }
    }

    private fun ragdoll(e: Thing, v: Vec2) {
        remove(e)
        val a = e.angle
        val c = cos(a)
        val s = sin(a)
        val group = -1
        val big = if (e.kind == Kind.BRUTE) 1.2f else 1f
        fun at(lx: Float, ly: Float) = Vec2(e.x + (lx * c - ly * s) * big, e.y + (lx * s + ly * c) * big)
        fun part(kind: Kind, lx: Float, ly: Float, w: Float, h: Float): Thing {
            val p = at(lx, ly)
            val hw = w * big
            val hh = h * big
            return add(Thing(kind, hw, hh, e.kind), if (kind == Kind.HEAD) circle(hw) else box(hw, hh), p.x, p.y, 0.9f,
                bounce = 0.2f, angle = a, category = LOOSE, mask = SOLID, group = group, velocity = v, spin = e.body.angularVelocity)
        }
        fun join(p: Thing, q: Thing, lx: Float, ly: Float, limit: Float) {
            val def = RevoluteJointDef()
            def.initialize(p.body, q.body, at(lx, ly))
            def.enableLimit = true
            def.lowerAngle = -limit
            def.upperAngle = limit
            world.createJoint(def)
        }
        val torso = part(Kind.LIMB, 0f, -0.03f, 0.13f, 0.17f)
        val head = part(Kind.HEAD, 0f, 0.29f, 0.17f, 0.17f)
        join(torso, head, 0f, 0.14f, 0.6f)
        for (side in listOf(-1f, 1f)) {
            val arm = part(Kind.LIMB, side * 0.17f, -0.02f, 0.05f, 0.14f)
            join(torso, arm, side * 0.14f, 0.1f, 2.6f)
            val leg = part(Kind.LIMB, side * 0.08f, -0.32f, 0.06f, 0.14f)
            join(torso, leg, side * 0.08f, -0.19f, 1.3f)
        }
    }

    private fun segmentDistance(p: Vec2, a: Vec2, b: Vec2): Float {
        val dx = b.x - a.x
        val dy = b.y - a.y
        val t = (((p.x - a.x) * dx + (p.y - a.y) * dy) / max(1e-4f, dx * dx + dy * dy)).coerceIn(0f, 1f)
        return hypot(p.x - a.x - dx * t, p.y - a.y - dy * t)
    }

    /** Collects hits during a physics step; [resolve] acts on them afterwards. */
    private inner class Impacts : ContactListener {
        override fun beginContact(contact: Contact) {
            val a = contact.fixtureA.body.userData as Thing
            val b = contact.fixtureB.body.userData as Thing
            a.touched = true
            b.touched = true
            for (t in arrayOf(a, b)) if (t.kind == Kind.SHOT && t.weapon == Weapon.GRENADE) cue(Cue.BOUNCE, t.x, t.y)
        }

        override fun postSolve(contact: Contact, impulse: ContactImpulse) {
            var hit = 0f
            for (i in 0 until min(impulse.count, impulse.normalImpulses.size)) hit += impulse.normalImpulses[i]
            harm(contact.fixtureA.body.userData as Thing, hit)
            harm(contact.fixtureB.body.userData as Thing, hit)
        }

        private fun harm(t: Thing, hit: Float) {
            when (t.kind) {
                Kind.ENEMY -> if (hit > 2.6f) t.doomed = true
                Kind.FLOATER -> if (hit > 0.8f) t.doomed = true
                Kind.BRUTE -> if (hit > 14f) t.doomed = true
                Kind.GLASS -> if (hit > 2.2f) t.doomed = true
                Kind.WOOD -> if (hit > 11f) t.doomed = true
                Kind.TNT -> if (hit > 5f && t.fuse < 0) t.fuse = 0.05f
                else -> {}
            }
        }

        override fun endContact(contact: Contact) {}
        override fun preSolve(contact: Contact, oldManifold: Manifold) {}
    }
}

fun degrees(radians: Float) = (radians * 180 / PI).toFloat()
