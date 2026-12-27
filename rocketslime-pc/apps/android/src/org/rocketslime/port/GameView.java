package org.rocketslime.port;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Rect;
import android.graphics.RectF;
import android.os.Build;
import android.view.HapticFeedbackConstants;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowInsets;

/** Both screens, the buttons on the glass, and everything that comes in from fingers, controllers and keyboards. */
final class GameView extends View {
    GameLoop loop;
    Runnable menu;
    boolean showButtons = true, swap, smooth;
    volatile boolean pen;
    volatile int penX, penY;
    private volatile int glass, pad, stick;

    private final Rect upper = new Rect(), lower = new Rect(), srcU = new Rect(0, 0, 256, 192), srcL = new Rect(0, 192, 256, 384), safe = new Rect();
    private final Paint pic = new Paint(), ink = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path arrow = new Path();
    private float cx, cy, cr;                                             // the cross
    private final int[] bit = {Engine.A, Engine.B, Engine.X, Engine.Y, Engine.L, Engine.R, Engine.SELECT, Engine.START, 0};
    private final String[] name = {"A", "B", "X", "Y", "L", "R", "SELECT", "START", "\u2261"};
    private final RectF[] box = new RectF[9];
    private int penId = -1;

    GameView(Context c) {
        super(c);
        for (int i = 0; i < box.length; i++) box[i] = new RectF();
        setFocusable(true); setFocusableInTouchMode(true); setKeepScreenOn(true);
        ink.setTextAlign(Paint.Align.CENTER);
    }

    int keys() { return glass | pad | stick; }

    void letGo() { glass = pad = stick = 0; pen = false; penId = -1; invalidate(); }

    // ------------------------------------------------------------ places

    @Override public WindowInsets onApplyWindowInsets(WindowInsets in) {
        if (Build.VERSION.SDK_INT >= 28 && in.getDisplayCutout() != null) {
            android.view.DisplayCutout d = in.getDisplayCutout();
            safe.set(d.getSafeInsetLeft(), d.getSafeInsetTop(), d.getSafeInsetRight(), d.getSafeInsetBottom());
        } else safe.setEmpty();
        layoutAll();
        return super.onApplyWindowInsets(in);
    }

    @Override protected void onSizeChanged(int w, int h, int ow, int oh) { layoutAll(); }

    private static void put(Rect r, float x, float y, float w) { r.set(Math.round(x), Math.round(y), Math.round(x + w), Math.round(y + w * .75f)); }

    void layoutAll() {
        int x0 = safe.left, y0 = safe.top, w = getWidth() - safe.left - safe.right, h = getHeight() - safe.top - safe.bottom;
        if (w <= 0 || h <= 0) return;
        float dp = getResources().getDisplayMetrics().density;
        Rect big = swap ? upper : lower, small = swap ? lower : upper;
        if (h > w) {                                                      // upright: one above the other, the buttons below
            float room = showButtons ? Math.max(h * .30f, Math.min(270 * dp, h * .42f)) : 0, s = Math.min(w, (h - room) / 1.5f), x = x0 + (w - s) / 2;
            float y = showButtons ? y0 : y0 + (h - s * 1.5f) / 2;
            put(upper, x, y, s); put(lower, x, y + s * .75f, s);
            float top = y + s * 1.5f, H = y0 + h - top, u = Math.min(w / 9.4f, H / 6.2f), mid = top + H * .56f;
            cx = x0 + u * 2.45f; cy = mid; cr = u * 1.95f;
            diamond(x0 + w - u * 2.45f, mid, u);
            box[4].set(x0 + u * .3f, top + u * .2f, x0 + u * 2.7f, top + u * 1.2f); box[5].set(x0 + w - u * 2.7f, top + u * .2f, x0 + w - u * .3f, top + u * 1.2f);
            float b = y0 + h - u * .95f, m = x0 + w / 2f;
            box[6].set(m - u * 2.1f, b, m - u * .15f, b + u * .75f); box[7].set(m + u * .15f, b, m + u * 2.1f, b + u * .75f);
            box[8].set(m - u * .55f, top + u * .2f, m + u * .55f, top + u * 1.2f);
        } else {                                                          // lying: the screen where the action is as high as the glass, the other one beside it
            float u = Math.min(h / 9f, w / 18f), col = showButtons ? u * 4.2f : 0, s = Math.min(h / .75f, w - 2 * col), left = Math.max(col, Math.min(w - s - col, h * .48f));
            if (!showButtons) { float t = Math.min(w / 2f, h / .75f); put(upper, x0 + w / 2f - t, y0 + (h - t * .75f) / 2, t); put(lower, x0 + w / 2f, y0 + (h - t * .75f) / 2, t); }
            else { put(big, x0 + left + (w - left - col - s) / 2, y0 + (h - s * .75f) / 2, s); put(small, x0, y0, left - u * .1f); }
            cx = x0 + left / 2; cy = y0 + h - u * 2.2f; cr = u * 1.95f;
            diamond(x0 + w - col / 2, y0 + h - u * 2.4f, u * .92f);
            float ly = Math.min(y0 + left * .75f + u * .1f, cy - cr - u * .9f), rx = x0 + w - col;
            box[4].set(x0 + u * .2f, ly, x0 + u * 2.4f, ly + u * .85f); box[5].set(x0 + w - u * 2.4f, y0 + u * .2f, x0 + w - u * .2f, y0 + u * 1.15f);
            box[6].set(rx + u * .3f, y0 + u * 1.6f, rx + u * 2f, y0 + u * 2.3f); box[7].set(rx + u * 2.3f, y0 + u * 1.6f, rx + u * 4f, y0 + u * 2.3f);
            box[8].set(rx + u * .3f, y0 + u * .2f, rx + u * 1.3f, y0 + u * 1.15f);
        }
        if (!showButtons) box[8].set(x0 + w - 44 * dp, y0 + 4 * dp, x0 + w - 4 * dp, y0 + 44 * dp);
        invalidate();
    }

    private void diamond(float x, float y, float u) {                     // as on the DS: A right, B below, X above, Y left
        float d = u * 1.3f, r = u * .82f;
        box[0].set(x + d - r, y - r, x + d + r, y + r); box[1].set(x - r, y + d - r, x + r, y + d + r);
        box[2].set(x - r, y - d - r, x + r, y - d + r); box[3].set(x - d - r, y - r, x - d + r, y + r);
    }

    // ------------------------------------------------------------ picture

    @Override protected void onDraw(Canvas c) {
        c.drawColor(Color.BLACK);
        Bitmap b = loop == null ? null : loop.newest();
        pic.setFilterBitmap(smooth);
        if (b != null) { c.drawBitmap(b, srcU, upper, pic); c.drawBitmap(b, srcL, lower, pic); }
        int on = glass;
        if (showButtons) {
            ink.setStyle(Paint.Style.FILL); ink.setColor(0x40FFFFFF); c.drawCircle(cx, cy, cr, ink);
            int[] dir = {Engine.RIGHT, Engine.DOWN, Engine.LEFT, Engine.UP};
            for (int i = 0; i < 4; i++) {
                c.save(); c.translate(cx, cy); c.rotate(90 * i);
                arrow.rewind(); arrow.moveTo(cr * .90f, 0); arrow.lineTo(cr * .50f, -cr * .27f); arrow.lineTo(cr * .50f, cr * .27f); arrow.close();
                ink.setColor((on & dir[i]) != 0 ? 0xFF5ABEFF : 0xB0FFFFFF); c.drawPath(arrow, ink); c.restore();
            }
        }
        for (int i = showButtons ? 0 : 8; i < box.length; i++) {
            RectF r = box[i]; float q = Math.min(r.width(), r.height());
            ink.setStyle(Paint.Style.FILL); ink.setColor(bit[i] != 0 && (on & bit[i]) != 0 ? 0xC05ABEFF : 0x50FFFFFF); c.drawRoundRect(r, q / 2, q / 2, ink);
            ink.setColor(0xE0FFFFFF); ink.setTextSize(i == 6 || i == 7 ? Math.min(q * .5f, r.width() * .23f) : q * .55f);
            c.drawText(name[i], r.centerX(), r.centerY() - (ink.ascent() + ink.descent()) / 2, ink);
        }
        if (loop != null && loop.fast) { ink.setColor(0xFFFFFFFF); ink.setTextSize(cr * .3f); c.drawText("\u25B6\u25B6 " + loop.fps, lower.centerX(), lower.top + cr * .4f, ink); }
    }

    // ------------------------------------------------------------ fingers

    private int buttonAt(float x, float y) {
        int v = 0;
        if (!showButtons) return 0;
        for (int i = 0; i < 8; i++) { RectF r = box[i]; float m = Math.min(r.width(), r.height()) * .16f; if (x >= r.left - m && x <= r.right + m && y >= r.top - m && y <= r.bottom + m) v |= bit[i]; }
        float dx = x - cx, dy = y - cy, d = dx * dx + dy * dy;
        if (d < cr * cr * 1.7f && d > cr * cr * .03f) {                   // eight directions
            double a = Math.toDegrees(Math.atan2(dy, dx));
            if (Math.abs(a) < 67.5) v |= Engine.RIGHT;
            if (Math.abs(a) > 112.5) v |= Engine.LEFT;
            if (a > 22.5 && a < 157.5) v |= Engine.DOWN;
            if (a < -22.5 && a > -157.5) v |= Engine.UP;
        }
        return v;
    }

    private void penTo(float x, float y) {
        penX = Math.max(0, Math.min(255, (int) ((x - lower.left) * 256 / lower.width())));
        penY = Math.max(0, Math.min(191, (int) ((y - lower.top) * 192 / lower.height())));
        pen = true;
    }

    @Override public boolean onTouchEvent(MotionEvent e) {
        int act = e.getActionMasked(), at = e.getActionIndex(), old = glass, v = 0;
        if (act == MotionEvent.ACTION_CANCEL) { letGo(); return true; }
        if (act == MotionEvent.ACTION_DOWN || act == MotionEvent.ACTION_POINTER_DOWN) {
            float x = e.getX(at), y = e.getY(at);
            if (box[8].contains(x, y)) { letGo(); performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY); if (menu != null) menu.run(); return true; }
            if (buttonAt(x, y) == 0 && penId < 0 && lower.contains((int) x, (int) y)) penId = e.getPointerId(at);
        }
        boolean up = act == MotionEvent.ACTION_UP || act == MotionEvent.ACTION_POINTER_UP;
        if (up && e.getPointerId(at) == penId) { penId = -1; pen = false; }
        for (int i = 0; i < e.getPointerCount(); i++) {
            if (up && i == at) continue;
            if (e.getPointerId(i) == penId) penTo(e.getX(i), e.getY(i)); else v |= buttonAt(e.getX(i), e.getY(i));
        }
        glass = v;
        if ((v & ~old) != 0) performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
        if (v != old) invalidate();
        return true;
    }

    // ------------------------------------------------------------ controllers and keyboards

    private static int keyBit(int k) {
        switch (k) {
            case KeyEvent.KEYCODE_BUTTON_A: case KeyEvent.KEYCODE_X: return Engine.B;       // by place, as on the DS: the right one is A, the lower one B
            case KeyEvent.KEYCODE_BUTTON_B: case KeyEvent.KEYCODE_Z: return Engine.A;
            case KeyEvent.KEYCODE_BUTTON_X: case KeyEvent.KEYCODE_A: return Engine.Y;
            case KeyEvent.KEYCODE_BUTTON_Y: case KeyEvent.KEYCODE_S: return Engine.X;
            case KeyEvent.KEYCODE_BUTTON_L1: case KeyEvent.KEYCODE_BUTTON_L2: case KeyEvent.KEYCODE_Q: return Engine.L;
            case KeyEvent.KEYCODE_BUTTON_R1: case KeyEvent.KEYCODE_BUTTON_R2: case KeyEvent.KEYCODE_W: return Engine.R;
            case KeyEvent.KEYCODE_BUTTON_START: case KeyEvent.KEYCODE_ENTER: return Engine.START;
            case KeyEvent.KEYCODE_BUTTON_SELECT: case KeyEvent.KEYCODE_SHIFT_RIGHT: return Engine.SELECT;
            case KeyEvent.KEYCODE_DPAD_CENTER: return Engine.A;
            case KeyEvent.KEYCODE_DPAD_UP: return Engine.UP;
            case KeyEvent.KEYCODE_DPAD_DOWN: return Engine.DOWN;
            case KeyEvent.KEYCODE_DPAD_LEFT: return Engine.LEFT;
            case KeyEvent.KEYCODE_DPAD_RIGHT: return Engine.RIGHT;
            default: return 0;
        }
    }

    boolean key(KeyEvent e) {
        int b = keyBit(e.getKeyCode());
        if (b == 0) return false;
        if (e.getAction() == KeyEvent.ACTION_DOWN) pad |= b; else if (e.getAction() == KeyEvent.ACTION_UP) pad &= ~b;
        return true;
    }

    @Override public boolean onGenericMotionEvent(MotionEvent e) {
        if ((e.getSource() & InputDevice.SOURCE_CLASS_JOYSTICK) == 0 || e.getActionMasked() != MotionEvent.ACTION_MOVE) return super.onGenericMotionEvent(e);
        float x = e.getAxisValue(MotionEvent.AXIS_X), y = e.getAxisValue(MotionEvent.AXIS_Y), hx = e.getAxisValue(MotionEvent.AXIS_HAT_X), hy = e.getAxisValue(MotionEvent.AXIS_HAT_Y);
        stick = (x < -.4f || hx < -.5f ? Engine.LEFT : 0) | (x > .4f || hx > .5f ? Engine.RIGHT : 0) | (y < -.4f || hy < -.5f ? Engine.UP : 0) | (y > .4f || hy > .5f ? Engine.DOWN : 0);
        return true;
    }
}
