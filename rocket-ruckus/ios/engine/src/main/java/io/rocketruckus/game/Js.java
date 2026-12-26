package io.rocketruckus.game;

import org.teavm.jso.JSBody;
import org.teavm.jso.JSFunctor;
import org.teavm.jso.JSObject;

/** Everything the bridge needs from the browser. */
public final class Js {
    private Js() {}

    @JSFunctor public interface Call extends JSObject { void run(); }
    @JSFunctor public interface Text extends JSObject { void run(String value); }
    @JSFunctor public interface Touch extends JSObject { boolean run(int action, double x, double y); }

    // ---- Page ----
    @JSBody(params = "tag", script = "return document.createElement(tag);")
    public static native JSObject element(String tag);
    @JSBody(params = {"parent", "child"}, script = "parent.appendChild(child);")
    public static native void append(JSObject parent, JSObject child);
    @JSBody(params = "e", script = "while (e.firstChild) e.removeChild(e.firstChild);")
    public static native void clear(JSObject e);
    @JSBody(params = "e", script = "e.remove();")
    public static native void remove(JSObject e);
    @JSBody(params = {"e", "name", "value"}, script = "e.style.setProperty(name, value);")
    public static native void style(JSObject e, String name, String value);
    @JSBody(params = {"e", "name", "value"}, script = "e.setAttribute(name, value);")
    public static native void attribute(JSObject e, String name, String value);
    @JSBody(params = {"e", "text"}, script = "e.textContent = text;")
    public static native void text(JSObject e, String text);
    @JSBody(params = {"e", "name"}, script = "return e[name];")
    public static native double number(JSObject e, String name);
    @JSBody(params = {"e", "y"}, script = "e.scrollTop = y;")
    public static native void scroll(JSObject e, double y);
    @JSBody(params = {"e", "f"}, script = "e.onclick = f;")
    public static native void click(JSObject e, Call f);
    @JSBody(params = "e", script = "document.getElementById('app').replaceChildren(e);")
    public static native void show(JSObject e);
    @JSBody(params = "e", script = "document.getElementById('app').appendChild(e);")
    public static native void showOver(JSObject e);
    @JSBody(params = "side", script = "return parseFloat(getComputedStyle(document.getElementById('safe'))['padding-' + side]) || 0;")
    public static native double safeArea(String side);
    @JSBody(params = "f", script = "window.addEventListener('resize', f);")
    public static native void onResize(Call f);
    @JSBody(params = {"shown", "hidden"}, script = "document.addEventListener('visibilitychange', function () { document.hidden ? hidden() : shown(); }); window.addEventListener('pagehide', hidden);")
    public static native void onVisibility(Call shown, Call hidden);
    @JSBody(script = "return window.devicePixelRatio || 1;")
    public static native double pixelRatio();
    @JSBody(script = "return performance.now();")
    public static native double now();
    @JSBody(params = {"f", "ms"}, script = "setTimeout(f, ms);")
    public static native void later(Call f, int ms);
    @JSBody(params = "f", script = "requestAnimationFrame(f);")
    public static native void frame(Call f);
    @JSBody(script = "return typeof document === 'undefined';")
    public static native boolean inWorker();

    /** For test/engine.js. */
    @JSBody(params = "text", script = "globalThis.replayResult = text;")
    public static native void report(String text);

    /** Follows one finger: 0 down, 1 up, 2 move, 3 cancelled, as in Android's MotionEvent. */
    @JSBody(params = {"e", "f"}, script = """
        var my_finger = null;
        function my_at(my_ev, my_action) { var my_r = e.getBoundingClientRect(); return f(my_action, my_ev.clientX - my_r.left, my_ev.clientY - my_r.top); }
        e.addEventListener('pointerdown', function (my_ev) {
            if (my_finger !== null) return;
            if (my_at(my_ev, 0)) { my_finger = my_ev.pointerId; try { e.setPointerCapture(my_finger); } catch (_) {} }
        });
        e.addEventListener('pointermove', function (my_ev) { if (my_ev.pointerId === my_finger) my_at(my_ev, 2); });
        e.addEventListener('pointerup', function (my_ev) { if (my_ev.pointerId === my_finger) { my_finger = null; my_at(my_ev, 1); } });
        e.addEventListener('pointercancel', function (my_ev) { if (my_ev.pointerId === my_finger) { my_finger = null; my_at(my_ev, 3); } });
        """)
    public static native void touch(JSObject e, Touch f);

    // ---- Saving: the app keeps a copy in the iPhone's own settings store, since web storage may be cleared ----
    @JSBody(params = "name", script = """
        try { if (window.savedGame && window.savedGame[name]) return window.savedGame[name]; } catch (_) {}
        try { return localStorage.getItem('rocket-ruckus.' + name); } catch (_) { return null; }
        """)
    public static native String load(String name);
    @JSBody(params = {"name", "value"}, script = """
        try { localStorage.setItem('rocket-ruckus.' + name, value); } catch (_) {}
        try { window.webkit.messageHandlers.save.postMessage([name, value]); } catch (_) {}
        """)
    public static native void save(String name, String value);
    @JSBody(script = "try { window.webkit.messageHandlers.thump.postMessage(''); } catch (_) {}")
    public static native void thump();

    // ---- Drawing ----
    @JSBody(params = {"canvas", "w", "h"}, script = "canvas.width = w; canvas.height = h; return canvas.getContext('2d');")
    public static native JSObject context(JSObject canvas, int w, int h);
    @JSBody(script = "return new Path2D();")
    public static native JSObject path();
    @JSBody(params = {"p", "x", "y"}, script = "p.moveTo(x, y);")
    public static native void moveTo(JSObject p, float x, float y);
    @JSBody(params = {"p", "x", "y"}, script = "p.lineTo(x, y);")
    public static native void lineTo(JSObject p, float x, float y);
    @JSBody(params = {"p", "a", "b", "x", "y"}, script = "p.quadraticCurveTo(a, b, x, y);")
    public static native void quadTo(JSObject p, float a, float b, float x, float y);
    @JSBody(params = "p", script = "p.closePath();")
    public static native void close(JSObject p);
    @JSBody(params = {"c", "color"}, script = "c.fillStyle = color;")
    public static native void fillStyle(JSObject c, String color);
    @JSBody(params = {"c", "color", "width", "cap", "join"}, script = "c.strokeStyle = color; c.lineWidth = width; c.lineCap = cap; c.lineJoin = join;")
    public static native void strokeStyle(JSObject c, String color, float width, String cap, String join);
    @JSBody(params = {"c", "x0", "y0", "x1", "y1", "from", "to"}, script = "var my_g = c.createLinearGradient(x0, y0, x1, y1); my_g.addColorStop(0, from); my_g.addColorStop(1, to); c.fillStyle = my_g;")
    public static native void gradient(JSObject c, float x0, float y0, float x1, float y1, String from, String to);
    @JSBody(params = {"c", "stroke"}, script = "stroke ? c.stroke() : c.fill();")
    public static native void paint(JSObject c, boolean stroke);
    @JSBody(params = {"c", "p", "stroke"}, script = "stroke ? c.stroke(p) : c.fill(p);")
    public static native void paint(JSObject c, JSObject p, boolean stroke);
    @JSBody(params = {"c", "x", "y", "w", "h"}, script = "c.beginPath(); c.rect(x, y, w, h);")
    public static native void rect(JSObject c, float x, float y, float w, float h);
    @JSBody(params = {"c", "l", "t", "r", "b", "k"}, script = """
        c.beginPath(); c.moveTo(l + k, t); c.arcTo(r, t, r, b, k); c.arcTo(r, b, l, b, k); c.arcTo(l, b, l, t, k); c.arcTo(l, t, r, t, k); c.closePath();
        """)
    public static native void roundRect(JSObject c, float l, float t, float r, float b, float k);
    @JSBody(params = {"c", "x", "y", "rx", "ry", "from", "sweep", "pie"}, script = """
        c.beginPath(); if (pie) c.moveTo(x, y);
        c.ellipse(x, y, rx, ry, 0, from * Math.PI / 180, (from + sweep) * Math.PI / 180); if (pie) c.closePath();
        """)
    public static native void arc(JSObject c, float x, float y, float rx, float ry, float from, float sweep, boolean pie);
    @JSBody(params = {"c", "a", "b", "x", "y"}, script = "c.beginPath(); c.moveTo(a, b); c.lineTo(x, y);")
    public static native void line(JSObject c, float a, float b, float x, float y);
    @JSBody(params = "c", script = "c.save();")
    public static native void push(JSObject c);
    @JSBody(params = "c", script = "c.restore();")
    public static native void pop(JSObject c);
    @JSBody(params = {"c", "x", "y"}, script = "c.translate(x, y);")
    public static native void translate(JSObject c, float x, float y);
    @JSBody(params = {"c", "x", "y"}, script = "c.scale(x, y);")
    public static native void scale(JSObject c, float x, float y);
    @JSBody(params = {"c", "degrees"}, script = "c.rotate(degrees * Math.PI / 180);")
    public static native void rotate(JSObject c, float degrees);

    // ---- Sound. Browsers stay silent until the first touch, so everything waits for that. ----
    @JSBody(params = "f", script = """
        var my_Audio = window.AudioContext || window.webkitAudioContext;
        if (!my_Audio) return;
        var my_made = false;
        function my_wake() {
            if (!my_made) { my_made = true; window.gameAudio = new my_Audio(); f(); }
            if (window.gameAudio.state !== 'running') window.gameAudio.resume();
        }
        document.addEventListener('pointerup', my_wake, true);
        document.addEventListener('touchend', my_wake, true);
        """)
    public static native void onFirstTouch(Call f);
    @JSBody(params = {"samples", "rate"}, script = "var my_b = window.gameAudio.createBuffer(1, samples.length, rate); my_b.getChannelData(0).set(samples); return my_b;")
    public static native JSObject buffer(float[] samples, int rate);
    @JSBody(params = {"buffer", "volume", "rate"}, script = """
        var my_a = window.gameAudio; if (my_a.state !== 'running') return;
        var my_s = my_a.createBufferSource(), my_g = my_a.createGain();
        my_s.buffer = buffer; my_s.playbackRate.value = rate; my_g.gain.value = volume;
        my_s.connect(my_g); my_g.connect(my_a.destination); my_s.start();
        """)
    public static native void playBuffer(JSObject buffer, float volume, float rate);

    // ---- Building stages in a worker, which runs this same script ----
    @JSBody(params = {"request", "done", "failed"}, script = """
        try {
            if (window.stageWorker) window.stageWorker.terminate();
            if (!window.stageScript) window.stageScript = URL.createObjectURL(new Blob([document.getElementById('engine').textContent + '\\nmain([]);'], { type: 'text/javascript' }));
            var my_w = window.stageWorker = new Worker(window.stageScript);
            my_w.onmessage = function (my_e) { my_w.terminate(); if (window.stageWorker === my_w) { window.stageWorker = null; done(my_e.data); } };
            my_w.onerror = function (my_e) { my_e.preventDefault(); my_w.terminate(); if (window.stageWorker === my_w) { window.stageWorker = null; failed(); } };
            my_w.postMessage(request);
        } catch (_) { failed(); }
        """)
    public static native void askWorker(String request, Text done, Call failed);
    @JSBody(script = "if (window.stageWorker) { window.stageWorker.terminate(); window.stageWorker = null; }")
    public static native void stopWorker();
    @JSBody(params = "f", script = "self.onmessage = function (my_e) { f(my_e.data); };")
    public static native void onRequest(Text f);
    @JSBody(params = "text", script = "self.postMessage(text);")
    public static native void answer(String text);
}
