package com.hasbro.dropmix.preservation;

import android.app.*;
import android.content.*;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.text.SimpleDateFormat;
import java.util.*;
import java.util.concurrent.*;
import static com.hasbro.dropmix.preservation.Golden.*;

/** Private landscape activity. Opening it pauses Unity before taking a snapshot. */
public final class Backups extends Activity {
    private static final int EXPORT = 10, IMPORT = 11;
    private static final int BG = 0xff101323, PANEL = 0xff262c45, MUTED = 0xffc4cbe1;
    private static final ExecutorService WORK = Executors.newSingleThreadExecutor();
    private Golden game;
    private LinearLayout body;
    private TextView status;
    private boolean busy;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        game = (Golden) getApplication();
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(BG);
        body = new LinearLayout(this);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setGravity(Gravity.CENTER_VERTICAL);
        body.setPadding(dp(20), dp(14), dp(20), dp(14));
        scroll.addView(body, -1, -2);
        Viewport page = new Viewport(scroll, 610);
        page.setBackgroundColor(BG);
        setContentView(page);

        LinearLayout title = row();
        HeaderIcon back = new HeaderIcon(this, Icon.BACK, v -> { if (!busy) finish(); });
        title.addView(back, dp(46), dp(46));
        title.addView(label("Backup & restore", 23, INK, true));
        text("Scanned cards are saved automatically on this device, even with swaps on.", 15, MUTED);
        String summary = count(game.ownedCount(), "collected card") + "   ·   " + count(game.catalog().count(), "saved swap");
        text(summary, 16, GOLD);
        text("Save your mix library, collection and swaps in one file. Choose where to keep it in Android’s file picker.", 15, MUTED);
        LinearLayout actions = row();
        action(actions, "Back up", true, v -> pick(EXPORT));
        action(actions, "Restore", false, v -> pick(IMPORT));
        if (game.previous().isFile())
            action(row(), "Undo last restore", false, v -> run("Checking previous data…",
                    () -> confirmOnUi(SaveBackup.load(game.previous(), game.catalog()))));
        status = text("", 14, MINT);
    }

    private static String count(int n, String item) { return n + " " + item + (n == 1 ? "" : "s"); }

    private int dp(int n) { return Math.round(n * getResources().getDisplayMetrics().density); }

    private LinearLayout row() {
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER_VERTICAL);
        body.addView(row, -1, -2);
        return row;
    }

    private TextView label(String s, int size, int color, boolean strong) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_DIP, size);
        t.setTextColor(color);
        if (strong) t.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        return t;
    }

    private TextView text(String s, int size, int color) {
        TextView t = label(s, size, color, false);
        t.setPadding(0, dp(7), 0, dp(5));
        body.addView(t, -1, -2);
        return t;
    }

    private void action(LinearLayout row, String name, boolean primary, View.OnClickListener listener) {
        TextView button = label(name, 16, primary ? BG : INK, true);
        button.setGravity(Gravity.CENTER);
        button.setFocusable(true);
        GradientDrawable shape = new GradientDrawable();
        shape.setCornerRadius(dp(12));
        shape.setColor(primary ? MINT : PANEL);
        button.setBackground(shape);
        button.setOnClickListener(v -> { if (!busy) listener.onClick(v); });
        button.setMinHeight(dp(48));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, -2, 1);
        row.setPadding(0, dp(10), 0, 0);
        if (row.getChildCount() > 0) params.leftMargin = dp(12);
        row.addView(button, params);
    }

    private void pick(int request) {
        boolean export = request == EXPORT;
        Intent intent = new Intent(export ? Intent.ACTION_CREATE_DOCUMENT : Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType(export ? "application/octet-stream" : "*/*");
        if (export) {
            String date = new SimpleDateFormat("yyyy-MM-dd-HHmm", Locale.US).format(new Date());
            intent.putExtra(Intent.EXTRA_TITLE, "DropMix-" + date + ".dmgb");
        }
        try {
            startActivityForResult(intent, request);
        } catch (ActivityNotFoundException | SecurityException e) {
            AppLog.error("Backup file picker unavailable", e);
            status.setText("Android’s file picker is unavailable.");
        }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (result != RESULT_OK || data == null) return;
        Uri uri = data.getData();
        if (uri == null || !"content".equals(uri.getScheme())) {
            status.setText("Choose a document in Android’s file picker.");
            return;
        }
        if (request == EXPORT) run("Saving backup…", () -> {
            SaveBackup save = game.capture();
            try (OutputStream output = getContentResolver().openOutputStream(uri, "wt")) {
                if (output == null) throw new IOException();
                save.write(new BufferedOutputStream(output));
            }
            AppLog.info("Backup saved");
            done("Backup saved. Keep this file somewhere safe.");
        });
        if (request == IMPORT) run("Checking backup…", () -> {
            SaveBackup save;
            try (InputStream input = getContentResolver().openInputStream(uri)) {
                if (input == null) throw new IOException();
                save = SaveBackup.read(new BufferedInputStream(input), game.catalog());
            }
            confirmOnUi(save);
        });
    }

    private interface Task { void execute() throws IOException; }

    private void run(String message, Task task) {
        busy = true;
        AppLog.info("Backup " + message);
        status.setText(message);
        WORK.execute(() -> {
            try { task.execute(); }
            catch (IOException | RuntimeException error) {
                AppLog.error("Backup operation failed", error);
                done("Couldn’t complete this operation. Check the file and free space. Your current saves are unchanged.");
            }
        });
    }

    private void done(String message) {
        runOnUiThread(() -> {
            busy = false;
            status.setText(message);
        });
    }

    private void confirmOnUi(SaveBackup save) {
        runOnUiThread(() -> {
            if (isFinishing() || isDestroyed()) return;
            done("");
            String mixes = save.mixes.length == 0 ? "no saved mix file" : "a saved mix library";
            new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert)
                    .setTitle("Replace your current saves?")
                    .setMessage("This backup contains " + count(save.cards.size(), "card") + ", "
                            + count(save.swapCount, "swap") + " and " + mixes + ".\n\nOnly restore a file you trust. DropMix will close. "
                            + "Reopen it to finish restoring. You can undo this from Backup & restore.")
                    .setNegativeButton("Cancel", null)
                    .setPositiveButton("Restore & close", (dialog, button) -> run("Preparing restore…", () -> {
                        game.stage(save);
                        // This activity sits above Unity in the same task.
                        // Both must finish before Prepare can apply the save.
                        runOnUiThread(this::finishAffinity);
                    })).show();
        });
    }

    @Override public void onBackPressed() { if (!busy) super.onBackPressed(); }
}
