package org.rocketslime.port;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;

/** Asks once for the player's own ROM (the app holds no game), copies it into the app's private folder and plays it. */
public final class MainActivity extends Activity {
    private static final int ROM = 1, SAVE_OUT = 2, SAVE_IN = 3;
    private GameView view;
    private GameLoop loop;
    private boolean playing, front, busy;
    private AlertDialog dialog;
    private SharedPreferences set;

    private File file(String n) { return new File(getFilesDir(), n); }
    private void toast(String s) { Toast.makeText(this, s, Toast.LENGTH_SHORT).show(); }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        set = getSharedPreferences("settings", MODE_PRIVATE);
        if (Build.VERSION.SDK_INT >= 28) { WindowManager.LayoutParams p = getWindow().getAttributes(); p.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES; getWindow().setAttributes(p); }
        if (file("game.nds").exists()) begin(); else welcome(null);
    }

    private void welcome(String why) {
        playing = false;
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL); l.setGravity(Gravity.CENTER); l.setBackgroundColor(0xFF223C82);
        int p = (int) (24 * getResources().getDisplayMetrics().density); l.setPadding(p, p, p, p);
        TextView t = new TextView(this); t.setTextSize(24); t.setTextColor(0xFFFFFFFF); t.setGravity(Gravity.CENTER); t.setText(R.string.app);
        TextView s = new TextView(this); s.setTextSize(16); s.setTextColor(0xFFDDE8FF); s.setGravity(Gravity.CENTER); s.setPadding(0, p, 0, p);
        s.setText((why == null ? "" : why + "\n\n") + "This app does not contain the game. Choose your own ROM of Dragon Quest Heroes: Rocket Slime (USA), an unpacked .nds file. It is copied into the app once.");
        Button b = new Button(this); b.setText("Choose ROM"); b.setOnClickListener(v -> pick());
        l.addView(t); l.addView(s); l.addView(b, new LinearLayout.LayoutParams(-2, -2));
        setContentView(l); b.requestFocus();
    }

    private void open(String action, int code, String title) {
        Intent i = new Intent(action).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
        if (title != null) i.putExtra(Intent.EXTRA_TITLE, title);
        try { startActivityForResult(i, code); } catch (RuntimeException e) { toast("No file chooser on this device"); }
    }
    private void pick() { open(Intent.ACTION_OPEN_DOCUMENT, ROM, null); }

    private static long copy(InputStream in, OutputStream out, long most) throws IOException {
        byte[] b = new byte[1 << 16]; long n = 0;
        for (int k; (k = in.read(b)) > 0; ) { n += k; if (n > most) throw new IOException("The file is too large"); out.write(b, 0, k); }
        return n;
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        Uri u = result == RESULT_OK && data != null ? data.getData() : null;
        if (u == null || busy) return;
        if (code == ROM) {
            busy = true; toast("Copying the ROM\u2026");
            new Thread(() -> {
                String bad = null; File t = file("game.new");
                try (InputStream in = getContentResolver().openInputStream(u); OutputStream out = new FileOutputStream(t)) { copy(in, out, 1L << 29); }
                catch (IOException | RuntimeException e) { bad = "The file cannot be read."; }
                if (bad == null) {
                    byte[] h = new byte[16];
                    try (FileInputStream f = new FileInputStream(t)) { if (f.read(h) < 16 || h[12] != 'A' || h[13] != 'D' || h[14] != 'Q' || h[15] != 'E') bad = h[0] == 'P' && h[1] == 'K' ? "This is a packed file. Unpack it first and choose the .nds file." : "This is not Dragon Quest Heroes: Rocket Slime (USA)."; }
                    catch (IOException e) { bad = "The file cannot be read."; }
                }
                final String why = bad;
                runOnUiThread(() -> {
                    busy = false;
                    if (why != null) { t.delete(); if (playing) toast(why); else welcome(why); return; }
                    halt(); if (!t.renameTo(file("game.nds"))) { toast("No room for the ROM"); return; }
                    file("resume.state").delete(); begin();
                });
            }).start();
        } else if (code == SAVE_OUT) {
            try (InputStream in = new FileInputStream(file("rocketslime.sav")); OutputStream out = getContentResolver().openOutputStream(u)) { copy(in, out, 1 << 20); toast("Save copied"); }
            catch (IOException | RuntimeException e) { toast("The save cannot be written"); }
        } else if (code == SAVE_IN) {
            File t = file("save.new"); long n = 0;
            try (InputStream in = getContentResolver().openInputStream(u); OutputStream out = new FileOutputStream(t)) { n = copy(in, out, 1 << 20); }
            catch (IOException | RuntimeException e) { n = 0; }
            if (n < 8192) { t.delete(); toast("This is not a save of the game (8 KB or more)"); return; }
            halt(); synchronized (GameLoop.ENGINE) { Engine.flush(); }                // nothing old is left to be written over it
            if (t.renameTo(file("rocketslime.sav"))) { file("resume.state").delete(); begin(); toast("Save loaded, the game starts anew"); }
        }
    }

    private void begin() {
        String bad;
        synchronized (GameLoop.ENGINE) {
            bad = Engine.open(file("game.nds").getPath(), file("rocketslime.sav").getPath());
            if (bad == null) Engine.load(file("resume.state").getPath());                  // go on where the app was left
        }
        if (bad != null) { file("game.nds").delete(); welcome(bad); return; }
        view = new GameView(this); loop = new GameLoop(view); view.loop = loop; view.menu = this::menu;
        view.swap = set.getBoolean("swap", false); view.smooth = set.getBoolean("smooth", false); view.showButtons = set.getBoolean("buttons", true); loop.muted = set.getBoolean("muted", false);
        setContentView(view); view.requestFocus(); playing = true; fullScreen();
        if (front) loop.start();
    }

    private void halt() { if (loop != null) { loop.stop(); if (view != null) view.letGo(); } }

    private void put(String k, boolean v) { set.edit().putBoolean(k, v).apply(); }

    private void menu() {
        if (!playing || dialog != null) return;
        halt();
        List<String> n = new ArrayList<>(); List<Runnable> r = new ArrayList<>();
        n.add("Go on"); r.add(() -> { });
        n.add("Quick save"); r.add(() -> { synchronized (GameLoop.ENGINE) { toast(Engine.store(file("quick.state").getPath()) ? "Quick save done" : "Quick save failed"); } });
        n.add("Quick load"); r.add(() -> { synchronized (GameLoop.ENGINE) { toast(Engine.load(file("quick.state").getPath()) ? "Quick save loaded" : "There is no quick save"); } });
        n.add(loop.fast ? "Normal speed" : "Fast forward"); r.add(() -> loop.fast = !loop.fast);
        n.add("Swap large and small screen (landscape)"); r.add(() -> { view.swap = !view.swap; put("swap", view.swap); view.layoutAll(); });
        n.add(view.smooth ? "Sharp picture" : "Smooth picture"); r.add(() -> { view.smooth = !view.smooth; put("smooth", view.smooth); });
        n.add(view.showButtons ? "Hide the buttons on the screen" : "Show the buttons on the screen"); r.add(() -> { view.showButtons = !view.showButtons; put("buttons", view.showButtons); view.layoutAll(); });
        n.add(loop.muted ? "Sound on" : "Sound off"); r.add(() -> { loop.muted = !loop.muted; put("muted", loop.muted); });
        n.add("Copy the game's save to a file"); r.add(() -> { synchronized (GameLoop.ENGINE) { Engine.flush(); } if (file("rocketslime.sav").exists()) open(Intent.ACTION_CREATE_DOCUMENT, SAVE_OUT, "rocketslime.sav"); else toast("The game has not saved yet"); });
        n.add("Use a save from a file"); r.add(() -> open(Intent.ACTION_OPEN_DOCUMENT, SAVE_IN, null));
        n.add("Choose another ROM"); r.add(this::pick);
        n.add("Quit"); r.add(this::finish);
        dialog = new AlertDialog.Builder(this).setTitle(R.string.app).setItems(n.toArray(new String[0]), (d, i) -> r.get(i).run()).create();
        dialog.setOnDismissListener(d -> { dialog = null; fullScreen(); if (front && playing && loop != null && !isFinishing()) loop.start(); });
        dialog.show();
    }

    @SuppressWarnings("deprecation") private void fullScreen() {
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    @Override public void onWindowFocusChanged(boolean on) { super.onWindowFocusChanged(on); if (on && playing) fullScreen(); if (!on && view != null) view.letGo(); }
    @Override protected void onResume() { super.onResume(); front = true; if (playing && dialog == null) loop.start(); }

    @Override protected void onPause() {
        front = false; halt();
        if (playing) synchronized (GameLoop.ENGINE) { Engine.flush(); Engine.store(file("resume.state").getPath()); }
        super.onPause();
    }

    @Override public boolean dispatchKeyEvent(KeyEvent e) {
        if (playing && dialog == null) {
            int k = e.getKeyCode();
            if (k == KeyEvent.KEYCODE_BACK || k == KeyEvent.KEYCODE_ESCAPE || k == KeyEvent.KEYCODE_MENU || k == KeyEvent.KEYCODE_BUTTON_MODE) { if (e.getAction() == KeyEvent.ACTION_UP && !e.isCanceled()) menu(); return true; }
            if (view.key(e)) return true;
        }
        return super.dispatchKeyEvent(e);
    }
}
