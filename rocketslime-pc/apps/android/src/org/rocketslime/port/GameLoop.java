package org.rocketslime.port;

import android.graphics.Bitmap;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioTrack;
import android.os.Process;

/** Runs the game on its own thread. The sound device sets the pace; without one, the clock does. */
final class GameLoop {
    static final Object ENGINE = new Object();
    private static final int FRAME = Engine.RATE * 10000 / 598261;        // sound samples per picture

    private final GameView view;
    private final Bitmap[] pics = new Bitmap[3];
    private int back = 0, ready = -1, shown = -1;
    private volatile boolean run;
    private Thread thread;
    volatile boolean fast, muted;
    volatile int fps;

    GameLoop(GameView v) {
        view = v;
        for (int i = 0; i < 3; i++) pics[i] = Bitmap.createBitmap(256, 384, Bitmap.Config.ARGB_8888);
    }

    void start() {
        if (thread != null) return;
        run = true;
        thread = new Thread(this::loop, "game");
        thread.start();
    }

    void stop() {
        Thread t = thread;
        if (t == null) return;
        run = false;
        try { t.join(); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        thread = null;
    }

    /** The newest finished picture; it stays untouched until the next call. */
    synchronized Bitmap newest() {
        if (ready >= 0) { shown = ready; ready = -1; }
        return shown < 0 ? null : pics[shown];
    }

    void draw() {                                                         // called with ENGINE held
        int b;
        synchronized (this) { for (b = 0; b == shown || b == ready; ) b++; back = b; }
        Engine.picture(pics[b]);
        synchronized (this) { ready = b; }
        view.postInvalidateOnAnimation();
    }

    private AudioTrack sound() {
        try {
            int min = AudioTrack.getMinBufferSize(Engine.RATE, AudioFormat.CHANNEL_OUT_STEREO, AudioFormat.ENCODING_PCM_16BIT);
            AudioTrack t = new AudioTrack(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_GAME).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build(),
                    new AudioFormat.Builder().setSampleRate(Engine.RATE).setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).setEncoding(AudioFormat.ENCODING_PCM_16BIT).build(),
                    Math.max(min, FRAME * 4 * 5), AudioTrack.MODE_STREAM, 0);
            if (t.getState() == AudioTrack.STATE_INITIALIZED) { t.play(); return t; }
            t.release();
        } catch (RuntimeException e) { /* no sound device: play on without */ }
        return null;
    }

    private void loop() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_DISPLAY);
        AudioTrack track = sound();
        short[] buf = new short[16384];
        long due = System.nanoTime(), tick = due;
        int skipped = 0, count = 0;
        final long step = 16715112L;                                      // 1 / 59.8261 s
        while (run) {
            long now = System.nanoTime();
            boolean quick = fast;
            if (now - due > 250000000L) due = now;
            boolean draw = quick ? count % 4 == 0 : now - due < step * 3 / 2 || skipped >= 3;      // too slow: leave out pictures, keep the speed of the game
            int n;
            synchronized (ENGINE) {
                n = Engine.frame(view.keys(), view.pen, view.penX, view.penY, draw, buf);
                if (draw) draw();
            }
            skipped = draw ? 0 : skipped + 1;
            count++;
            due += step;
            if (now - tick >= 1000000000L) { fps = (int) Math.round(count * 1e9 / (now - tick)); count = 0; tick = now; }
            if (quick) { due = System.nanoTime(); continue; }
            if (track != null) {
                if (muted) java.util.Arrays.fill(buf, 0, n, (short) 0);
                if (track.write(buf, 0, n) < 0) { track.release(); track = sound(); }
                // the blocking write keeps time; the clock follows it slowly, so that both never drift apart
                long d = System.nanoTime() - due;
                if (d < -step * 2) due += d + step * 2;
            }
            long wait = due - System.nanoTime() - (track != null ? step : 0);
            if (wait > 0) try { Thread.sleep(wait / 1000000L, (int) (wait % 1000000L)); } catch (InterruptedException e) { break; }
        }
        if (track != null) { track.pause(); track.flush(); track.release(); }
    }
}
