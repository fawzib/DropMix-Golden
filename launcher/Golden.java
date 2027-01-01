package com.hasbro.dropmix.preservation;

import android.app.*;
import android.bluetooth.BluetoothGatt;
import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RenderEffect;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.*;
import android.os.*;
import android.opengl.ETC1;
import android.system.Os;
import android.text.*;
import android.text.style.ForegroundColorSpan;
import android.text.style.UnderlineSpan;
import android.util.LruCache;
import android.util.TypedValue;
import android.view.*;
import android.view.animation.AlphaAnimation;
import android.view.animation.Animation;
import android.view.animation.TranslateAnimation;
import android.view.inputmethod.*;
import android.widget.*;
import java.io.*;
import java.nio.*;
import java.nio.channels.FileChannel;
import java.util.*;
import java.util.concurrent.*;

/** Adds About, Swaps and Update to the home screen's top bar. */
public final class Golden extends Application implements Application.ActivityLifecycleCallbacks {
    private static final int BG = 0xff101323, PANEL = 0xff1e2338, EDGE = 0xff363d55, MUTED = 0xffb2bad3;
    static final int INK = 0xfffafaff, MINT = 0xff56e6d2, GOLD = 0xffffcf73;
    final Updater updates = new Updater(this);
    private Menu menu;
    private Activity foreground;
    private Activity game;
    private volatile CardStorage.Plan cards;
    private volatile boolean lostCard;
    private boolean needsSetup, auditPending;
    private AlertDialog storageDialog;
    private final String prefix = "bin/Data/sharedassets0.assets.split";
    private MappedByteBuffer shared;
    private Firmware firmware;
    private boolean loadingFirmware;
    private Swaps swaps;
    private SharedPreferences prefs;
    private String saved;
    private final ExecutorService decoder = Executors.newSingleThreadExecutor();
    private final LruCache<String, Bitmap> covers = new LruCache<>(48);
    private final Handler main = new Handler(Looper.getMainLooper());

    @Override public void onCreate() {
        super.onCreate();
        registerActivityLifecycleCallbacks(this);
        IntentFilter media = new IntentFilter(Intent.ACTION_MEDIA_EJECT);
        media.addAction(Intent.ACTION_MEDIA_UNMOUNTED);
        media.addAction(Intent.ACTION_MEDIA_REMOVED);
        media.addAction(Intent.ACTION_MEDIA_BAD_REMOVAL);
        media.addDataScheme("file");
        registerReceiver(new BroadcastReceiver() {
            @Override public void onReceive(Context context, Intent event) {
                CardStorage.Plan current = cards;
                if (current == null || !current.external || event.getData() == null) return;
                String path = event.getData().getPath();
                if (path != null && current.sd.getPath().startsWith(path + "/")) {
                    lostCard = true;
                    if (foreground != null) showStorage(foreground);
                }
            }
        }, media);
        prefs = getSharedPreferences("golden_swaps", MODE_PRIVATE);
        // Keep the original preference so a pending deletion survives the upgrade.
        if (prefs.contains("cloneLogging")) setLogging(prefs.getBoolean("cloneLogging", false));
        try (InputStream first = getAssets().open(prefix + 243);
             InputStream second = getAssets().open(prefix + 244);
             InputStream level = getAssets().open("bin/Data/level0.split4")) {
            swaps = new Swaps(first, second, level);
            try {
                swaps.restore(prefs.getString("pairs", ""));
            } catch (IllegalArgumentException invalid) {
                AppLog.error("Invalid saved swaps", invalid);
                prefs.edit().remove("pairs").apply();
            }
            saved = swaps.save();
            // Keep the collection. Discard any previous process's update
            // commands and working copy before Unity can open the map.
            File scanMap = new File(getNoBackupFilesDir(), "scan.map");
            try (RandomAccessFile file = new RandomAccessFile(scanMap, "rw")) {
                file.setLength(Swaps.SIZE);
                file.setLength(Firmware.MAP_SIZE);
                shared = file.getChannel().map(FileChannel.MapMode.READ_WRITE, 0, Firmware.MAP_SIZE);
                shared.order(ByteOrder.LITTLE_ENDIAN);
            }
            firmware = new Firmware(shared);
            SaveBackup.initialize(shared, swaps);
            swaps.publish(shared);
            Os.setenv("GOLDEN_SCAN_MAP", scanMap.getAbsolutePath(), true);
            AppLog.info("Loaded " + swaps.cards.size() + " cards, " + swaps.enabledCount()
                    + " enabled of " + swaps.count() + " saved swaps");
        } catch (Exception error) {
            AppLog.error("Cannot initialize swaps", error);
            shared = null;
        }
    }

    boolean running() { return game != null && !game.isDestroyed(); }

    void useCards(CardStorage.Plan plan, boolean reused) {
        cards = plan;
        lostCard = false;
        needsSetup = false;
        auditPending = reused;
    }

    boolean usingCards(CardStorage.Plan plan) { return cards == plan && !lostCard; }

    private void showStorage(Activity activity) {
        if (activity.isFinishing() || activity.isDestroyed()) return;
        if (storageDialog != null) storageDialog.dismiss();
        AlertDialog.Builder dialog = new AlertDialog.Builder(activity, android.R.style.Theme_Material_Dialog_Alert);
        if (lostCard || needsSetup) {
            dialog.setTitle(lostCard ? "SD card disconnected" : "Card storage needs setup")
                    .setMessage("Close DropMix and check that your card is inserted. Reopen the app to check the library or choose device storage.")
                    .setCancelable(false)
                    .setPositiveButton("Close DropMix", (d, which) -> activity.finishAffinity());
        } else {
            CardStorage storage = new CardStorage(this);
            boolean toDevice = storage.wantsSD();
            File destination = toDevice ? null : CardStorage.removable(this);
            if (!toDevice && destination == null) {
                Toast.makeText(activity, "Insert a writable SD card and try again.", Toast.LENGTH_LONG).show();
                return;
            }
            String target = toDevice ? "device storage" : "the SD card";
            dialog.setTitle("Move card content to " + target + "?")
                    .setMessage("Reopen DropMix to finish. Allow about 600 MB free on " + target
                            + ". DropMix will verify the new library before removing identical copies. Your saves stay on the device.")
                    .setNegativeButton("Cancel", null)
                    .setPositiveButton("Move & close", (d, which) -> {
                        try {
                            storage.request(destination);
                            activity.finishAffinity();
                        } catch (IOException failure) {
                            AppLog.error("Storage move request failed", failure);
                            Toast.makeText(activity, failure.getMessage(), Toast.LENGTH_LONG).show();
                        }
                    });
        }
        storageDialog = dialog.show();
        storageDialog.setOnDismissListener(d -> { if (storageDialog == d) storageDialog = null; });
    }

    boolean setLogging(boolean enabled) {
        // Persist opt-out first. A pending false value retries cleanup after a storage failure.
        if (!enabled) prefs.edit().putBoolean("cloneLogging", false).apply();
        AppLog log = AppLog.session;
        if (log == null) {
            try {
                File directory = getExternalFilesDir(null);
                if (directory == null || !directory.isDirectory()) return false;
                log = new AppLog(directory, decoder);
            } catch (SecurityException unavailable) {
                return false;
            }
        }
        if (enabled) {
            if (AppLog.session == null) log.start();
            prefs.edit().putBoolean("cloneLogging", true).apply();
            log.record("Golden " + BuildConfig.RELEASE_TAG + " Android API " + Build.VERSION.SDK_INT
                    + " savedExtended=" + prefs.getBoolean("extendedNfc", false));
            return true;
        }
        boolean cleared = log.clear();
        if (cleared) prefs.edit().remove("cloneLogging").apply();
        return cleared;
    }

    private File mixFile() throws IOException {
        File directory = getExternalFilesDir(null);
        if (directory == null || !directory.isDirectory()) throw new IOException("Game storage unavailable.");
        return new File(directory, "snapshots.dat");
    }

    SaveBackup capture() throws IOException {
        return SaveBackup.capture(shared, swaps, mixFile());
    }

    Swaps catalog() { return swaps; }

    int ownedCount() { return SaveBackup.owned(shared, swaps).size(); }

    File previous() { return new File(getNoBackupFilesDir(), "before-restore"); }
    private File pending() { return new File(getNoBackupFilesDir(), "restore-pending"); }

    void stage(SaveBackup data) throws IOException {
        capture().store(previous());
        data.store(pending());
    }

    private void apply(SaveBackup data) throws IOException {
        data.install(mixFile(), shared, swaps);
        shared.force();
        saved = swaps.save();
        if (!prefs.edit().putString("pairs", saved).commit())
            throw new IOException("Cannot save swaps.");
    }

    // Prepare's worker runs before Unity loads the mix library. Keep both
    // full images until the last write commits, including across process death.
    void restorePending() throws IOException {
        File file = pending();
        if (!file.exists()) return;
        if (shared == null) throw new IOException("Player storage unavailable.");
        String status;
        try {
            apply(SaveBackup.load(file, swaps));
            AppLog.info("Restore complete");
            status = "Restored your mixes, collection and swaps.";
        } catch (IOException | RuntimeException failure) {
            AppLog.error("Restore failed, recovering previous data", failure);
            apply(SaveBackup.load(previous(), swaps));
            status = "Restore failed. Your previous data was recovered.";
        }
        if (!file.delete()) throw new IOException("Could not finish restoring player data.");
        final String message = status;
        main.post(() -> Toast.makeText(this, message, Toast.LENGTH_LONG).show());
    }

    public void onActivityResumed(Activity a) {
        if (!a.getClass().getName().equals("com.harmonixmusic.dropmix.DropmixActivity")) return;
        AppLog.info("Game resumed");
        foreground = a;
        if (cards != null && cards.external && !cards.sd.equals(CardStorage.removable(this))) lostCard = true;
        if (lostCard || needsSetup) showStorage(a);
        a.getWindow().getDecorView().post(() -> {
            if (foreground != a || a.isFinishing() || a.isDestroyed() || shared == null) return;
            if (menu == null || menu.a != a) {
                menu = new Menu(a);
                menu.attach();
            }
            menu.header.removeCallbacks(menu.checkHeader);
            menu.watchHeader();
            menu.applyPlayback();
            if (menu.firmwarePanel != null) menu.firmwarePanel.resume();
            else if (firmware.active() && menu.dialog == null) menu.open();
            updates.resume(a, shared, menu::refreshUpdate);
        });
    }
    public void onActivityCreated(Activity a, Bundle b) {
        if (!a.getClass().getName().equals("com.harmonixmusic.dropmix.DropmixActivity")) return;
        game = a;
        // Android may restore the game directly from Recents after process
        // death. Never start a migration or read a fallback path under Unity.
        if (cards == null) {
            CardStorage storage = new CardStorage(this);
            try {
                CardStorage.Plan plan = storage.plan(CardStorage.primary(this), CardStorage.removable(this));
                if (storage.readyForResume(plan)) useCards(plan, false);
                else needsSetup = true;
            } catch (IOException unavailable) {
                AppLog.error("Storage unavailable", unavailable);
                needsSetup = true;
            }
        }
    }
    public void onActivityPaused(Activity a) {
        if (foreground == a) {
            AppLog.info("Game paused");
            foreground = null;
        }
        if (menu != null && menu.a == a) {
            if (menu.boardPanel != null) menu.boardPanel.close();
            if (menu.firmwarePanel != null) menu.firmwarePanel.pause();
            menu.stopPlaybackCheck();
            menu.hideHeader();
        }
        updates.pause(a);
    }
    public void onActivityStarted(Activity a) {}
    public void onActivityStopped(Activity a) {}
    public void onActivitySaveInstanceState(Activity a, Bundle b) {}
    public void onActivityDestroyed(Activity a) {
        onActivityPaused(a);
        if (game == a) {
            game = null;
            cards = null;
            auditPending = false;
            if (storageDialog != null) storageDialog.dismiss();
        }
        if (menu != null && menu.a == a) {
            if (menu.prompt != null) menu.prompt.dismiss();
            if (menu.dialog != null) menu.dialog.dismiss();
            menu = null;
        }
    }

    @Override public void onTrimMemory(int level) {
        super.onTrimMemory(level);
        if (level >= TRIM_MEMORY_RUNNING_LOW) covers.evictAll();
    }

    // Only the decoder thread uses the two scratch buffers. Cache at most
    // 6 MiB of RGB565 thumbnails, irrespective of the size of the library.
    private ByteBuffer compressed, pixels;
    private Bitmap decode(String name) throws IOException {
        int size = CardArt.SIZE;
        if (pixels == null) {
            compressed = ByteBuffer.allocateDirect(size * size / 2);
            pixels = ByteBuffer.allocateDirect(size * size * 2).order(ByteOrder.nativeOrder());
        }
        compressed.clear();
        if (name.startsWith("@")) {
            int pos = CardArt.symbol(name.substring(1));
            byte[] symbol = new byte[size * size / 2];
            try (DataInputStream input = new DataInputStream(getAssets().open(prefix + (pos >>> 20)))) {
                int offset = pos & 0xfffff;
                if (input.skipBytes(offset) != offset) throw new EOFException();
                input.readFully(symbol);
            }
            compressed.put(symbol);
        } else {
            CardStorage.Plan current = cards;
            if (current == null || !name.matches("[a-z0-9_]+")) throw new IOException("Card art unavailable");
            compressed.put(CardArt.thumbnail(new File(current.root, "card_art/" + name)));
        }
        compressed.flip();
        pixels.clear();
        ETC1.decodeImage(compressed, pixels, size, size, 2, size * 2);
        pixels.rewind();
        Bitmap result = Bitmap.createBitmap(size, size, Bitmap.Config.RGB_565);
        result.copyPixelsFromBuffer(pixels);
        return result;
    }

    private final class Cover extends ImageView {
        volatile String request;
        Cover(Activity a) {
            super(a);
            setScaleY(-1); // Unity textures start at the bottom left.
            setScaleType(ScaleType.CENTER_CROP);
            setBackgroundColor(EDGE);
        }
        void bind(Swaps.Card card) { load(card.art); }
        void load(String name) {
            request = name;
            Bitmap ready = name == null ? null : covers.get(name);
            setImageBitmap(ready);
            if (ready != null || name == null) return;
            decoder.execute(() -> {
                if (!name.equals(request)) return;
                try {
                    Bitmap cached = covers.get(name);
                    final Bitmap image = cached != null ? cached : decode(name);
                    covers.put(name, image);
                    main.post(() -> {
                        if (name.equals(request)) setImageBitmap(image);
                    });
                } catch (IOException | RuntimeException error) {
                    AppLog.error("Cannot read card preview", error);
                }
            });
        }
    }

    // Small vector marks for the preview. Draw in a 24-unit square so the
    // same shapes work on the printed strip and in the information rows.
    private static final class PreviewIcon extends View {
        final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        final Path path = new Path();
        int power;
        String mark;

        PreviewIcon(Activity a, String name, int color) {
            super(a);
            paint.setColor(color);
            paint.setStrokeWidth(1.8f);
            paint.setStrokeCap(Paint.Cap.ROUND);
            paint.setStrokeJoin(Paint.Join.ROUND);
            bind(name);
        }
        void bind(String name) {
            if (name.equals(mark)) return;
            mark = name;
            path.rewind();
            paint.setAlpha(255);
            paint.setStyle(Paint.Style.STROKE);
            invalidate();
            power = name.length() == 1 ? Integer.parseInt(name) : 0;
            switch (name) {
                case "Vocals":
                    paint.setStyle(Paint.Style.FILL);
                    path.addArc(10, 2, 22, 14, 235, 160);
                    stroke(11, 5, 19, 13);
                    path.quadTo(16, 15, 13, 13);
                    path.lineTo(5, 22);
                    path.lineTo(2, 19);
                    path.lineTo(11, 11);
                    path.quadTo(9, 8, 11, 5);
                    break;
                case "Guitar":
                case "Strings":
                    stroke(12, 9, 19, 2, 22, 5, 15, 12);
                    path.cubicTo(16, 16, 13, 15, 12, 18);
                    path.cubicTo(10, 26, -2, 15, 5, 12);
                    path.cubicTo(9, 11, 7, 7, 12, 9);
                    circle(9, 15, 1.4f);
                    break;
                case "Drums":
                    path.addOval(3, 7, 21, 13, Path.Direction.CW);
                    stroke(3, 10, 3, 17);
                    path.cubicTo(3, 21, 21, 21, 21, 17);
                    path.lineTo(21, 10);
                    stroke(4, 3, 11, 9); stroke(15, 9, 21, 2);
                    stroke(7, 13, 7, 19); stroke(17, 13, 17, 19);
                    break;
                case "Synth":
                    path.addRoundRect(2, 5, 22, 19, 2, 2, Path.Direction.CW);
                    for (int x = 7; x <= 17; x += 5) stroke(x, 19, x, 6, x + 1, 6, x + 1, 12);
                    break;
                case "Horns":
                    stroke(3, 10, 14, 10, 21, 5, 21, 19, 14, 14, 6, 14, 6, 10);
                    stroke(3, 8, 3, 12); stroke(9, 7, 9, 10); stroke(12, 7, 12, 10);
                    break;
                case "Sampler":
                    for (int x : new int[]{3, 14}) for (int y : new int[]{3, 14})
                        path.addRoundRect(x, y, x + 7, y + 7, 1, 1, Path.Direction.CW);
                    break;
                case "Wild":
                    stroke(2, 10, 2, 14); stroke(7, 6, 7, 18); stroke(12, 3, 12, 21);
                    stroke(17, 7, 17, 17); stroke(22, 10, 22, 14);
                    break;
                case "Chip":
                    path.addRoundRect(5, 5, 19, 19, 3, 3, Path.Direction.CW);
                    path.addRoundRect(9, 9, 15, 15, 1, 1, Path.Direction.CW);
                    for (int p = 8; p <= 16; p += 4) {
                        stroke(p, 2, p, 5); stroke(p, 19, p, 22);
                        stroke(2, p, 5, p); stroke(19, p, 22, p);
                    }
                    break;
                case "Shield":
                    stroke(12, 2, 20, 5, 20, 11);
                    path.quadTo(20, 18, 12, 22);
                    path.quadTo(4, 18, 4, 11);
                    path.lineTo(4, 5); path.lineTo(12, 2);
                    stroke(8, 12, 11, 15, 16, 9);
                    break;
                case "Reflash":
                    path.addArc(3, 3, 21, 21, 5, 321);
                    stroke(20, 2, 20, 8, 14, 8);
                    break;
                case "Upgrade":
                    stroke(12, 16, 12, 3); stroke(6, 9, 12, 3, 18, 9);
                    stroke(4, 16, 4, 21, 20, 21, 20, 16);
                    break;
                case "Place":
                    stroke(12, 2, 12, 16); stroke(5, 9, 12, 16, 19, 9);
                    stroke(4, 21, 20, 21);
                    break;
                case "Checked": stroke(4, 12, 10, 18, 20, 6); break;
                case "Chevron": stroke(9, 5, 16, 12, 9, 19); break;
                case "Compare":
                    path.addRoundRect(2, 4, 10, 20, 2, 2, Path.Direction.CW);
                    path.addRoundRect(14, 4, 22, 20, 2, 2, Path.Direction.CW);
                    break;
                case "Reader": stroke(2, 12, 6, 12, 9, 4, 14, 20, 17, 12, 22, 12); break;
                case "Copy":
                    path.addRoundRect(8, 3, 20, 18, 2, 2, Path.Direction.CW);
                    stroke(5, 7, 3, 7, 3, 21, 15, 21);
                    stroke(14, 13, 14, 7, 17, 8);
                    circle(12.5f, 13, 1.5f);
                    break;
                case "Clone":
                    stroke(15, 2, 5, 2);
                    path.quadTo(3, 2, 3, 4);
                    path.lineTo(3, 17);
                    path.addRoundRect(7, 6, 21, 22, 2, 2, Path.Direction.CW);
                    stroke(14, 10, 15, 13, 18, 14, 15, 15, 14, 18, 13, 15, 10, 14, 13, 13, 14, 10);
                    break;
                case "Swap":
                    stroke(5, 8, 19, 8); stroke(15, 4, 19, 8, 15, 12);
                    stroke(19, 16, 5, 16); stroke(9, 12, 5, 16, 9, 20);
                    break;
                case "FX": stroke(14, 2, 4, 14, 11, 14, 10, 22, 20, 9, 13, 9, 14, 2); break;
                case "Key":
                    stroke(9, 18, 9, 5, 20, 3, 20, 16); stroke(9, 9, 20, 7);
                    circle(6, 18, 2.8f); circle(17, 16, 2.8f);
                    break;
                case "Tempo":
                    stroke(14, 5, 13, 3, 10, 3, 4, 21, 20, 21, 17, 12);
                    stroke(7, 14, 17, 14); stroke(11, 14, 19, 3); stroke(14, 6, 17, 8);
                    break;
                case "Genre":
                    circle(12, 12, 9); circle(12, 12, 2.6f);
                    path.addArc(6, 6, 18, 18, 180, 90); path.addArc(6, 6, 18, 18, 0, 90);
                    break;
                case "Series":
                    stroke(2, 8, 12, 3, 22, 8, 12, 13, 2, 8);
                    stroke(2, 12, 12, 17, 22, 12); stroke(2, 16, 12, 21, 22, 16);
                    break;
                case "Illustrator":
                    stroke(4, 15, 16, 3, 21, 8, 9, 20, 3, 21, 4, 15, 9, 20);
                    stroke(14, 5, 19, 10);
                    break;
            }
        }
        void circle(float x, float y, float r) { path.addCircle(x, y, r, Path.Direction.CW); }
        void stroke(int... p) {
            path.moveTo(p[0], p[1]);
            for (int i = 2; i < p.length; i += 2) path.lineTo(p[i], p[i + 1]);
        }
        @Override protected void onDraw(Canvas canvas) {
            canvas.scale(getWidth() / 24f, getHeight() / 24f);
            if (power == 0) canvas.drawPath(path, paint);
            else {
                paint.setStyle(Paint.Style.FILL);
                canvas.translate(4, 0);
                canvas.skew(-.18f, 0);
                for (int i = 0; i < 3; i++) {
                    paint.setAlpha(i < power ? 255 : 54);
                    canvas.drawRoundRect(i * 8, 12 - 5 * i, i * 8 + 5, 21, 1, 1, paint);
                }
            }
        }
    }

    enum Icon { ABOUT, BACK, SWAPS, UPDATE }

    static final class HeaderIcon extends View {
        private final Icon icon;
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path path = new Path();
        private int count;

        HeaderIcon(Context a, Icon icon, OnClickListener click) {
            super(a);
            this.icon = icon;
            setOnClickListener(click);
            setFocusable(true);
            paint.setStrokeJoin(Paint.Join.ROUND);
            paint.setStrokeCap(Paint.Cap.ROUND);
            paint.setStrokeWidth(3.6f);
            paint.setTypeface(Typeface.DEFAULT_BOLD);
            paint.setTextAlign(Paint.Align.CENTER);
            if (icon == Icon.ABOUT) {
                setContentDescription("About DropMix Golden");
                path.addCircle(20, 20, 14.6f, Path.Direction.CW);
                path.moveTo(20, 19); path.lineTo(20, 28);
            } else if (icon == Icon.BACK) {
                setContentDescription("Back to home");
                paint.setStrokeWidth(4);
                path.moveTo(26, 6); path.lineTo(12, 20); path.lineTo(26, 34);
            } else if (icon == Icon.UPDATE) {
                setContentDescription("Update available. Show update details.");
                path.moveTo(20, 6); path.lineTo(20, 23);
                path.moveTo(13, 16); path.lineTo(20, 23); path.lineTo(27, 16);
                path.moveTo(8, 25); path.lineTo(8, 32); path.lineTo(32, 32); path.lineTo(32, 25);
            } else {
                path.moveTo(6, 14); path.lineTo(32, 14);
                path.moveTo(26, 8); path.lineTo(32, 14); path.lineTo(26, 20);
                path.moveTo(34, 26); path.lineTo(8, 26);
                path.moveTo(14, 20); path.lineTo(8, 26); path.lineTo(14, 32);
            }
        }

        void setCount(int n) {
            count = n;
            setContentDescription("Card swaps, " + n + " active");
            invalidate();
        }

        @Override protected void drawableStateChanged() {
            super.drawableStateChanged();
            invalidate();
        }

        @Override protected void onDraw(Canvas canvas) {
            canvas.scale(getWidth() / 80f, getHeight() / 80f);
            if (isPressed() || isFocused()) {
                paint.setStyle(Paint.Style.FILL);
                paint.setColor(0x33ffffff);
                canvas.drawCircle(40, 40, 36, paint);
            }
            canvas.translate(20, 20);
            paint.setStyle(Paint.Style.STROKE);
            paint.setColor(icon == Icon.UPDATE ? MINT : INK);
            canvas.drawPath(path, paint);
            if (icon == Icon.ABOUT) {
                paint.setStyle(Paint.Style.FILL);
                canvas.drawCircle(20, 12.6f, 2.2f, paint);
            }
            if (count > 0) {
                paint.setStyle(Paint.Style.FILL);
                paint.setColor(GOLD);
                canvas.drawCircle(39, 2, count < 10 ? 11 : 14, paint);
                paint.setTextSize(count < 100 ? 15 : 13);
                paint.setColor(BG);
                canvas.drawText(Integer.toString(count), 39, 7, paint);
            }
        }
    }

    // Measure the page in the space it will actually occupy after scaling.
    // Android maps input through the same transform, including during a resize.
    static final class Viewport extends FrameLayout {
        private final View page;
        private final int maxWidth;

        Viewport(View page) { this(page, 0); }
        Viewport(View page, int maxWidth) {
            super(page.getContext());
            this.page = page;
            this.maxWidth = maxWidth;
            addView(page, new LayoutParams(-1, -1, Gravity.CENTER));
        }

        static float scale(float width, float height, float font) {
            float longer = Math.max(width, height), shorter = Math.min(width, height);
            // Keep room for more cards on tablets, but grow the controls too.
            float tablet = Math.min(1.75f, Math.min(longer / 960, shorter / 540));
            float preferred = Math.max(1, tablet) * Math.max(1, font);
            // Leave room for two comparison panels and the action bar. A
            // zero measure spec can occur while a dialog is being attached.
            return longer == 0 || shorter == 0 ? 1 : Math.min(preferred, Math.min(longer / 520, shorter / 300));
        }

        @Override protected void onMeasure(int w, int h) {
            int width = MeasureSpec.getSize(w), height = MeasureSpec.getSize(h);
            float density = getResources().getDisplayMetrics().density;
            float zoom = scale(width / density, height / density, getResources().getConfiguration().fontScale);
            page.setScaleX(zoom);
            page.setScaleY(zoom);
            int available = Math.round(width / zoom);
            if (maxWidth > 0) available = Math.min(available, Math.round(maxWidth * density));
            page.measure(MeasureSpec.makeMeasureSpec(available, MeasureSpec.EXACTLY),
                    MeasureSpec.makeMeasureSpec(Math.round(height / zoom),
                            maxWidth > 0 ? MeasureSpec.AT_MOST : MeasureSpec.EXACTLY));
            setMeasuredDimension(width, height);
        }
    }

    static final class CardSize {
        final int columns, height, titleLines, header, capacity;

        CardSize(int width, int available, float density) {
            int gap = Math.round(8 * density);
            int caption = Math.round(3 * density) + Math.round(16 * density) + Math.round(14 * density);
            // On short phones a smaller column lets two complete rows fit.
            int target = Math.max(Math.round(76 * density),
                    Math.min(Math.round(104 * density), available / 2 - Math.round(25 * density)));
            columns = Math.max(1, (width + gap) / (target + gap));
            int side = (width + gap) / columns - gap;
            // Keep the grid density stable. The strip takes up part of the old
            // cover area, with a shorter strip on tightly packed phone rows.
            int rows = Math.max(1, Math.round((available + gap) / (float) (side + caption + gap)));
            int fit = (available + gap) / rows - gap;
            titleLines = fit >= caption + side + Math.round(10 * density) ? 2 : 1;
            int maxHeight = caption + side + (titleLines - 1) * Math.round(16 * density) + gap;
            height = Math.max(caption + side * 3 / 4, Math.min(fit, maxHeight));
            header = Math.min(Math.round(20 * density), Math.max(Math.round(16 * density), height / 6));
            capacity = columns * ((available + gap) / (height + gap));
        }
    }

    // Match the proportions of a printed card. Leave room outside both
    // frames for the remove buttons and between them for the swap arrows.
    static final class PairSize {
        static final float ASPECT = 1.45f;
        final boolean stack;
        final int width, height, gap, inset;

        PairSize(int w, int h, float density) {
            stack = h >= Math.round(300 * density) && h > w;
            inset = Math.round(9 * density);
            gap = Math.round((!stack && w < 216 * density ? 24 : 34) * density);
            int available = h - 2 * inset, across = w - 2 * inset;
            if (stack) available = (available - gap) / 2;
            else across = (across - gap) / 2;
            width = Math.max(0, Math.min(across, Math.round(available / ASPECT)));
            height = Math.max(0, Math.min(available, Math.round(width * ASPECT)));
        }
    }

    // Reserve room for the printed ID and replacement before sizing the card.
    static final class ComparisonSize {
        final boolean tall, large;
        final int width, height, header, result, note;

        ComparisonSize(int panelWidth, int panelHeight, boolean warning, float density) {
            tall = panelHeight >= Math.round(365 * density);
            large = panelHeight >= Math.round(525 * density);
            note = warning ? Math.round((large ? 48 : 34) * density) : 0;
            int room = panelHeight - 2 * Math.round(10 * density) - note;
            header = tall ? Math.round((large ? 52 : 38) * density) : room / 3;
            result = tall ? Math.round((large ? 132 : 96) * density) : room - header;
            int available = tall ? room - header - result - Math.round(8 * density) : room;
            int across = tall ? panelWidth - Math.round(20 * density)
                    : Math.min(panelWidth * 45 / 100, panelWidth - Math.round(139 * density));
            width = Math.max(0, Math.min(across, Math.round(available / PairSize.ASPECT)));
            height = Math.max(0, Math.min(available, Math.round(width * PairSize.ASPECT)));
        }
    }

    // Keep each pair together with its controls. Short landscape windows
    // have room beside the cards for the switch and remove button.
    static final class SavedSize {
        final int columns, gap, arrow, width, height, itemHeight;
        final boolean beside;

        SavedSize(int w, int h, float density) {
            gap = Math.round(10 * density);
            boolean shortWindow = h < Math.round(204 * density);
            int minCell = Math.round((shortWindow ? 332 : 280) * density);
            columns = Math.max(1, (w + gap) / (minCell + gap));
            int cell = (w + gap) / columns - gap;
            beside = shortWindow || cell >= Math.round(382 * density);
            arrow = Math.round((cell < 320 * density ? 32 : 38) * density);
            int controls = Math.round((beside ? 0 : 52) * density);
            int across = cell - 2 * gap - arrow - (beside ? Math.round(98 * density) : 0);
            int rows = Math.max(1, (h + gap) / (Math.round(142 * density) + controls + 3 * gap));
            int room = (h + gap) / rows - 3 * gap - controls;
            int fit = Math.max(Math.round(88 * density), (int) (room / PairSize.ASPECT));
            width = Math.max(1, Math.min(Math.min(across / 2, fit), Math.round(136 * density)));
            height = Math.round(width * PairSize.ASPECT);
            itemHeight = height + 2 * gap + controls;
        }
    }

    // Fit complete rows where possible without shrinking the set symbols.
    static int setTileHeight(int available, float density) {
        int gap = Math.round(8 * density), min = Math.round(72 * density);
        int rows = Math.max(1, (available + gap) / (min + gap));
        return Math.max(min, Math.min(Math.round(88 * density), (available + gap) / rows - gap));
    }

    private final class Menu {
        final Activity a;
        final float density;
        Dialog dialog, prompt;
        BoardPanel boardPanel;
        boolean extended = prefs.getBoolean("extendedNfc", false);
        boolean resetMode, modeConfirmed;
        String modeStatus = extended ? "Waiting for a connected board." : "Mode 3 only by default.";
        BluetoothGatt modeLink;
        BoardWriter modeClient;
        BoardWriter.Cleanup panelExit;
        final Runnable checkPlayback = this::applyPlayback;

        void savePlayback(boolean value) {
            AppLog.info("Tap playback source=" + (boardPanel == null ? "Firmware" : "Clone Card")
                    + " extended=" + value + " previous=" + extended);
            extended = value;
            prefs.edit().putBoolean("extendedNfc", value).apply();
            resetMode = !value;
            stopPlaybackCheck();
            schedulePlayback();
        }

        void schedulePlayback() {
            AppLog.info("Playback scheduled extended=" + extended);
            modeConfirmed = false;
            modeLink = null;
            modeStatus = "Saved. Waiting for a connected board.";
            // Allow the panel's final cancel and light commands to finish.
            main.removeCallbacks(checkPlayback);
            main.postDelayed(checkPlayback, 1100);
        }

        void stopPlaybackCheck() {
            main.removeCallbacks(checkPlayback);
            if (modeClient != null) {
                modeClient.trace("Cancel playback check");
                modeClient.close();
                modeClient = null;
                modeLink = null;
            }
        }

        void applyPlayback() {
            main.removeCallbacks(checkPlayback);
            if (foreground != a || (!extended && !resetMode && panelExit == null)) return;
            main.postDelayed(checkPlayback, 2000);
            // The writer has closed before it reports a verified NFC-V result.
            if ((boardPanel != null && !boardPanel.playbackResult()) || firmware.active() || modeClient != null) return;
            // Resume can run before the panel's last Bluetooth callback.
            if (panelExit != null && !panelExit.released) return;
            BluetoothGatt link = Firmware.unityGatt();
            if (panelExit != null) {
                if (panelExit.token < 0 || link == null || !panelExit.current(link.getDevice())) {
                    panelExit = null;
                    if (!extended && !resetMode) return;
                } else if (!panelExit.checked) {
                    // Keep an existing confirmation on a clean exit. Check a lost exit once.
                    panelExit.checked = true;
                    modeLink = null;
                }
            }
            if (link == null || link.getService(BoardCheck.GAME) == null) {
                boolean changed = modeLink != null;
                if (changed) AppLog.info("Board disconnected");
                modeLink = null;
                modeConfirmed = false;
                modeStatus = "Saved. Waiting for a connected board.";
                if (changed && boardPanel != null) boardPanel.showPlayback();
                return;
            }
            if (modeLink == link) return;
            modeLink = link;
            modeConfirmed = false;
            modeStatus = "Checking playback support…";
            modeClient = new BoardWriter((step, text, ignored) -> {
                if (step == BoardWriter.Step.SCAN) return;
                modeClient = null;
                if (Firmware.unityGatt() != link) {
                    modeLink = null;
                    modeStatus = "Connection changed. Waiting for the board.";
                } else if (step == BoardWriter.Step.DONE) {
                    resetMode = false;
                    modeConfirmed = true;
                    modeStatus = extended ? "Extended Compatibility confirmed." : "Maximum Performance confirmed.";
                } else {
                    modeStatus = "Setting unconfirmed. Reconnect the board and retry with the bundled custom firmware.";
                    if (boardPanel == null) Toast.makeText(a, modeStatus, Toast.LENGTH_LONG).show();
                }
                AppLog.info("Playback extended=" + extended + " " + modeStatus);
                if (boardPanel != null) boardPanel.showPlayback();
            });
            if (boardPanel != null) boardPanel.showPlayback();
            modeClient.cleanup = panelExit;
            modeClient.configure(a, link.getDevice(), extended);
        }

        FrameLayout header;
        HeaderIcon about, handle, update;
        final Runnable checkHeader = this::watchHeader;
        TextView choose, setTab, savedTab, firmwareTab, closeTab, commit;
        FirmwarePanel firmwarePanel;
        TextView message, later, install;
        ProgressBar progress;
        SavedGrid pairs;
        GridView list;
        String setName;
        TextView setButton, step, expandSearch, pickerHint;
        CheckBox compatible;
        FrameLayout pages;
        ScrollView conflictDetails;
        TextView conflictButton;
        SetPicker setPicker;
        LinearLayout comparison;
        boolean pickingCards;
        LinearLayout content;
        Fitted slots;
        EditText query;
        Results results;
        Swaps.Card first, second;

        Menu(Activity a) {
            this.a = a;
            density = a.getResources().getDisplayMetrics().density;
        }

        int dp(int n) { return Math.round(n * density); }
        GradientDrawable shape(int color, int radius) {
            GradientDrawable d = new GradientDrawable();
            d.setColor(color);
            d.setCornerRadius(dp(radius));
            return d;
        }
        LinearLayout box(boolean horizontal) {
            LinearLayout v = new LinearLayout(a);
            v.setOrientation(horizontal ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
            v.setGravity(Gravity.CENTER_VERTICAL);
            return v;
        }
        // The viewport applies the font preference to text and its surrounding controls together.
        void size(TextView text, int value) {
            text.setTextSize(TypedValue.COMPLEX_UNIT_DIP, value);
        }
        TextView label(String text, int size, int color, boolean bold) {
            TextView v = new TextView(a);
            v.setText(text);
            v.setTextColor(color);
            size(v, size);
            v.setGravity(Gravity.CENTER_VERTICAL);
            if (bold) v.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
            return v;
        }
        TextView button(String title, View.OnClickListener click) {
            TextView v = label(title, 14, INK, true);
            v.setGravity(Gravity.CENTER);
            v.setPadding(dp(14), 0, dp(14), 0);
            v.setMinHeight(dp(42));
            v.setBackground(shape(PANEL, 12));
            v.setOnClickListener(click);
            v.setFocusable(true);
            return v;
        }
        void space(LinearLayout parent, int width, int height) {
            parent.addView(new Space(a), dp(width), dp(height));
        }
        void grow(LinearLayout parent, View child, float weight) {
            boolean row = parent.getOrientation() == LinearLayout.HORIZONTAL;
            parent.addView(child, new LinearLayout.LayoutParams(row ? 0 : -1, row ? -1 : 0, weight));
        }
        // Change axes without rebuilding either pane. Search, scroll and the
        // two selected cards survive a resize or a multi-window transition.
        abstract class Split extends LinearLayout {
            final int gap;
            final float firstWeight, stackedWeight;

            Split(int gap, float firstWeight, float stackedWeight) {
                super(a);
                this.gap = dp(gap);
                this.firstWeight = firstWeight;
                this.stackedWeight = stackedWeight;
            }
            abstract boolean stacked(int width, int height);
            @Override protected void onMeasure(int w, int h) {
                boolean stack = stacked(MeasureSpec.getSize(w), MeasureSpec.getSize(h));
                setOrientation(stack ? VERTICAL : HORIZONTAL);
                for (int i = 0; i < 2; i++) {
                    LayoutParams p = (LayoutParams) getChildAt(i).getLayoutParams();
                    p.width = stack ? -1 : 0;
                    p.height = stack ? 0 : -1;
                    p.weight = i == 1 ? 1 : stack ? stackedWeight : firstWeight;
                    p.leftMargin = i == 1 && !stack ? gap : 0;
                    p.topMargin = i == 1 && stack ? gap : 0;
                }
                super.onMeasure(w, h);
            }
        }
        // Build non-editable panels from their actual bounds, including
        // after the window changes.
        abstract class Fitted extends FrameLayout {
            int width, height;
            Fitted() { super(a); }
            abstract View build(int width, int height);
            void rebuild() { width = 0; requestLayout(); }
            @Override protected void onMeasure(int w, int h) {
                int x = MeasureSpec.getSize(w), y = MeasureSpec.getSize(h);
                if (x > 0 && y > 0 && (width != x || height != y)) {
                    width = x;
                    height = y;
                    removeAllViews();
                    addView(build(x, y), -1, -1);
                }
                super.onMeasure(w, h);
            }
        }
        void updateHandle() {
            handle.setCount(swaps.enabledCount());
        }

        void attach() {
            about = new HeaderIcon(a, Icon.ABOUT, v -> { if (onHome()) openAbout(); });
            handle = new HeaderIcon(a, Icon.SWAPS, v -> { if (onHome()) open(); });
            update = new HeaderIcon(a, Icon.UPDATE, v -> { if (onHome()) updates.open(); });
            updateHandle();
            // Unity centers a 1280 x 720 game rectangle within the window.
            // The slot beside Help belongs to the board battery indicator.
            header = new FrameLayout(a) {
                @Override protected void onLayout(boolean changed, int l, int t, int r, int b) {
                    float scale = Math.min(getWidth() / 1280f, getHeight() / 720f);
                    int top = Math.round((getHeight() - 720 * scale) / 2);
                    int side = Math.round(80 * scale);
                    place(about, 60, scale, side, top);
                    place(handle, 950, scale, side, top);
                    place(update, 860, scale, side, top);
                }
                void place(View icon, int center, float scale, int size, int top) {
                    int left = Math.round(getWidth() / 2f + (center - 640) * scale - size / 2f);
                    icon.layout(left, top, left + size, top + size);
                }
            };
            header.setVisibility(View.GONE);
            header.addView(about);
            header.addView(handle);
            header.addView(update);
            a.addContentView(header, new FrameLayout.LayoutParams(-1, -1));
        }

        boolean onHome() {
            return shared.get(Swaps.HOME_BAR) == 1;
        }

        // Unity switches pages inside one Activity. GONE forces a layout pass
        // so Android updates the transparent region above Unity's SurfaceView.
        void watchHeader() {
            if (auditPending && onHome() && !lostCard) {
                auditPending = false;
                Prepare.audit(Golden.this, cards);
            }
            if (shared.get(Swaps.STORAGE_REQUEST) != 0) {
                shared.put(Swaps.STORAGE_REQUEST, (byte) 0);
                if (storageDialog == null && foreground == a) showStorage(a);
            }
            int visibility = onHome() ? View.VISIBLE : View.GONE;
            if (header.getVisibility() != visibility)
                AppLog.info(visibility == View.VISIBLE ? "Home shown" : "Home hidden");
            header.setVisibility(visibility);
            header.postOnAnimation(checkHeader);
        }

        void hideHeader() {
            header.removeCallbacks(checkHeader);
            header.setVisibility(View.GONE);
        }

        void refreshUpdate() {
            Release release = updates.release;
            update.setVisibility(release == null ? View.GONE : View.VISIBLE);
            Updater.State state = updates.state;
            if (state == Updater.State.IDLE || release == null) {
                if (prompt != null) prompt.dismiss();
                prompt = null;
                return;
            }
            if (prompt == null) {
                prompt = new Dialog(a, android.R.style.Theme_Material_Dialog_NoActionBar);
                LinearLayout body = box(false);
                body.setPadding(dp(20), dp(18), dp(20), dp(18));
                body.setBackground(shape(PANEL, 16));
                body.addView(label("DropMix Golden " + release.tag, 19, INK, true), -1, -2);
                space(body, 0, 8);
                message = label("", 14, MUTED, false);
                body.addView(message, -1, -2);
                progress = new ProgressBar(a, null, android.R.attr.progressBarStyleHorizontal);
                progress.setProgressTintList(ColorStateList.valueOf(MINT));
                body.addView(progress, -1, dp(18));
                space(body, 0, 16);
                LinearLayout actions = box(true);
                later = button("Later", v -> updates.cancel());
                later.setBackground(shape(EDGE, 10));
                install = button("Update", v -> updates.download());
                install.setBackground(shape(MINT, 10));
                install.setTextColor(BG);
                grow(actions, later, 1);
                space(actions, 10, 0);
                grow(actions, install, 1);
                body.addView(actions, -1, dp(46));
                ScrollView scroll = new ScrollView(a);
                scroll.addView(body, -1, -2);
                Viewport panel = new Viewport(scroll, 350);
                prompt.setContentView(panel);
                prompt.setOnCancelListener(d -> updates.cancel());
                Window w = prompt.getWindow();
                w.setBackgroundDrawable(new ColorDrawable(0));
                w.getDecorView().setSystemUiVisibility(a.getWindow().getDecorView().getSystemUiVisibility());
                prompt.show();
                w.setLayout(-1, -1);
            }
            boolean offer = state == Updater.State.DETAILS || state == Updater.State.FAILED;
            boolean fetching = state == Updater.State.DOWNLOADING;
            boolean canCancel = offer || fetching || state == Updater.State.VERIFYING;
            prompt.setCancelable(canCancel);
            later.setVisibility(canCancel ? View.VISIBLE : View.GONE);
            later.setText(offer ? "Later" : "Cancel");
            install.setVisibility(offer ? View.VISIBLE : View.GONE);
            install.setText(state == Updater.State.FAILED ? "Retry" : "Update");
            progress.setVisibility(fetching ? View.VISIBLE : View.GONE);
            progress.setProgress(updates.percent);
            String size = Math.max(1, Math.round(release.size / 1_000_000d)) + " MB";
            switch (state) {
                case DETAILS: message.setText(size + " download from GitHub"); break;
                case DOWNLOADING: message.setText("Downloading " + size + " · " + updates.percent + "%"); break;
                case VERIFYING: message.setText("Verifying APK…"); break;
                case SETTINGS: message.setText("Allow installs from DropMix to continue."); break;
                case INSTALLING: message.setText("Confirm the update in Android."); break;
                case FAILED: message.setText("Update could not finish. Try again later."); break;
                default: message.setText("Preparing update…");
            }
        }

        void openAbout() {
            if (dialog != null) return;
            Dialog page = new Dialog(a, android.R.style.Theme_Material_NoActionBar_Fullscreen);
            dialog = page;
            page.setContentView(new About(a, page::dismiss));
            page.getWindow().getDecorView().setSystemUiVisibility(a.getWindow().getDecorView().getSystemUiVisibility());
            page.setOnDismissListener(d -> { if (dialog == page) dialog = null; });
            page.show();
        }

        void open() {
            if (dialog != null && dialog.isShowing()) return;
            first = second = null;
            setName = null;
            dialog = new Dialog(a, android.R.style.Theme_Material_NoActionBar_Fullscreen) {
                @Override protected void onStart() {
                    super.onStart();
                    shared.put(Firmware.OVERLAY, (byte) 1);
                    AppLog.info("Swaps opened");
                }
                @Override protected void onStop() {
                    shared.put(Firmware.OVERLAY, (byte) 0);
                    AppLog.info("Swaps closed");
                    super.onStop();
                }
                @Override public void onBackPressed() {
                    if (!goBack()) super.onBackPressed();
                }
            };
            LinearLayout root = box(false);
            root.setBackgroundColor(BG);
            root.setPadding(dp(16), dp(8), dp(16), dp(10));
            LinearLayout header = new LinearLayout(a) {
                @Override protected void onMeasure(int w, int h) {
                    boolean narrow = MeasureSpec.getSize(w) < dp(610);
                    getChildAt(0).setVisibility(narrow ? GONE : VISIBLE);
                    for (int i = 1; i < getChildCount(); i++) {
                        View child = getChildAt(i);
                        if (child instanceof TextView) {
                            int pad = dp(MeasureSpec.getSize(w) < dp(325) ? 1 : narrow ? 4 : 14);
                            size((TextView) child, MeasureSpec.getSize(w) < dp(410) ? 12 : 14);
                            child.setPadding(pad, 0, pad, 0);
                            LayoutParams p = (LayoutParams) child.getLayoutParams();
                            p.weight = narrow ? 1 : 0;
                        }
                    }
                    super.onMeasure(w, h);
                }
            };
            header.setGravity(Gravity.CENTER_VERTICAL);
            grow(header, line("Card swaps", 21, INK, true), 1);
            choose = button("Cards", v -> { if (leaveFirmware()) picker(); });
            setTab = button("Swap sets", v -> { if (leaveFirmware()) browseSets(true); });
            savedTab = button("", v -> { if (leaveFirmware()) manage(); });
            firmwareTab = button("Firmware", v -> showFirmware());
            header.addView(choose);
            space(header, 6, 0);
            header.addView(setTab);
            space(header, 6, 0);
            header.addView(savedTab);
            space(header, 6, 0);
            header.addView(firmwareTab);
            space(header, 16, 0);
            closeTab = button("Close", v -> { if (leaveFirmware()) dialog.dismiss(); });
            closeTab.setTextColor(MINT);
            header.addView(closeTab);
            root.addView(header, -1, dp(44));
            space(root, 0, 8);
            content = box(false);
            grow(root, content, 1);
            pages = new FrameLayout(a) {
                @Override protected void onSizeChanged(int w, int h, int oldW, int oldH) {
                    super.onSizeChanged(w, h, oldW, oldH);
                    hideConflicts();
                }
            };
            pages.addView(root, -1, -1);
            dialog.setContentView(new Viewport(pages));
            Window w = dialog.getWindow();
            w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN
                    | WindowManager.LayoutParams.SOFT_INPUT_ADJUST_PAN);
            w.getDecorView().setSystemUiVisibility(a.getWindow().getDecorView().getSystemUiVisibility());
            dialog.setOnDismissListener(d -> {
                hideConflicts();
                if (boardPanel != null) boardPanel.close();
                if (firmwarePanel != null) firmwarePanel.pause();
                firmwarePanel = null;
                dialog = null;
                compatible = null;
                query = null;
                slots = null;
                content = null;
                results = null;
                list = null;
                pairs = null;
                pages = null;
                setPicker = null;
                comparison = null;
                setButton = step = expandSearch = pickerHint = null;
                savedTab = choose = setTab = firmwareTab = closeTab = commit = null;
            });
            if (swaps.count() > 0) manage();
            else picker();
            if (firmware.active()) showFirmware();
            dialog.show();
        }
        boolean goBack() {
            if (firmwarePanel != null) {
                if (firmware.phase == Firmware.ANYWAY || firmware.phase == Firmware.PROMPT)
                    firmwarePanel.send(Firmware.CANCEL);
                else leaveFirmware();
            } else if (conflictDetails != null) hideConflicts();
            else if (setPicker != null) setPicker.back();
            else if (comparison != null) showComparison(null);
            else return false;
            return true;
        }
        void tab(boolean picking) {
            hideConflicts();
            hideKeyboard();
            if (setPicker != null) setPicker.close();
            pickingCards = picking;
            comparison = null;
            content.removeAllViews();
            pairs = null;
            savedTab.setText("Saved (" + swaps.count() + ")");
            highlight(picking ? choose : savedTab);
        }
        void highlight(TextView current) {
            for (TextView v : new TextView[]{choose, setTab, savedTab, firmwareTab}) {
                boolean selected = v == current;
                v.setBackground(shape(selected ? 0xff163d42 : PANEL, 12));
                v.setTextColor(selected ? MINT : MUTED);
            }
        }
        void showFirmware() {
            if (firmwarePanel != null || boardPanel != null) return;
            hideKeyboard();
            content.setVisibility(View.GONE);
            highlight(firmwareTab);
            firmwarePanel = new FirmwarePanel();
            grow((LinearLayout) content.getParent(), firmwarePanel, 1);
            firmwarePanel.resume();
            if (loadingFirmware || firmware.customReady) return;
            loadingFirmware = true;
            decoder.execute(() -> {
                byte[] checked = null;
                try (InputStream in = getAssets().open(Firmware.ASSET);
                     InputStream manifest = getAssets().open(Firmware.MANIFEST)) {
                    checked = firmware.readCustom(in, manifest);
                } catch (IOException error) {
                    AppLog.error("Custom firmware unavailable", error);
                }
                byte[] bytes = checked;
                main.post(() -> {
                    firmware.prepared(bytes);
                    loadingFirmware = false;
                });
            });
        }

        boolean leaveFirmware() {
            if (firmwarePanel == null) return true;
            if (firmware.locked()) return false;
            firmwarePanel.pause();
            ((LinearLayout) content.getParent()).removeView(firmwarePanel);
            firmwarePanel = null;
            content.setVisibility(View.VISIBLE);
            highlight(pickingCards ? choose : savedTab);
            return true;
        }

        final class FirmwarePanel extends ScrollView implements Runnable {
            boolean loggedImage;
            final LinearLayout body = box(false);
            final TextView percent = label("", 17, MINT, true);
            final ProgressBar bar = new ProgressBar(a, null, android.R.attr.progressBarStyleHorizontal);
            String previous;
            boolean compact, revealTopic;
            String topic = "";

            FirmwarePanel() {
                super(a);
                body.setPadding(0, dp(4), 0, dp(6));
                addView(body, -1, -2);
                bar.setProgressTintList(ColorStateList.valueOf(MINT));
            }

            @Override protected void onMeasure(int w, int h) {
                boolean narrow = MeasureSpec.getSize(w) < dp(576);
                if (compact != narrow) {
                    compact = narrow;
                    if (firmware.phase == Firmware.IDLE) render(firmware);
                }
                super.onMeasure(w, h);
            }

            @Override protected void onLayout(boolean changed, int l, int t, int r, int b) {
                super.onLayout(changed, l, t, r, b);
                if (revealTopic && body.getChildCount() > 0) {
                    revealTopic = false;
                    View last = body.getChildAt(body.getChildCount() - 1);
                    scrollTo(0, Math.min(last.getTop(), last.getBottom() + dp(6) - getHeight()));
                }
            }

            void resume() {
                AppLog.info("Firmware panel resumed");
                firmware.listen(true, SystemClock.elapsedRealtime());
                run();
            }

            void pause() {
                AppLog.info("Firmware panel paused");
                main.removeCallbacks(this);
                // Keep receiving the result across Activity recreation. Closing an
                // idle screen or a prompt must instead revoke any pending consent.
                if (foreground == a || (firmware.phase != Firmware.TRANSFER && firmware.phase != Firmware.VERIFY))
                    firmware.listen(false, 0);
                setKeepScreenOn(false);
            }

            void send(int command) {
                if (modeClient != null && (command == Firmware.CUSTOM || command == Firmware.STOCK)) return;
                if (foreground == a && firmwarePanel == this) {
                    boolean queued = firmware.request(command);
                    AppLog.info("Firmware request=" + (command == Firmware.CUSTOM ? "custom" : command == Firmware.STOCK
                            ? "stock" : command == Firmware.ACCEPT ? "continue" : command == Firmware.CONFIRM
                            ? "confirm" : command == Firmware.CANCEL ? "cancel" : "reset")
                            + " queued=" + queued + " target=" + firmware.selected);
                    if (queued) run();
                }
            }

            public void run() {
                main.removeCallbacks(this);
                if (firmwarePanel != this || foreground != a) return;
                Firmware f = firmware;
                f.refresh(SystemClock.elapsedRealtime());
                boolean busy = f.locked();
                setKeepScreenOn(busy);
                dialog.setCancelable(!busy);
                for (TextView tab : new TextView[]{choose, setTab, savedTab, closeTab}) {
                    tab.setEnabled(!busy);
                    tab.setAlpha(busy ? .5f : 1f);
                }
                String key = f.phase + "/" + f.state + "/" + f.version + "/" + f.selected + "/" +
                        f.customReady + "/" + f.customFailed + "/" + f.ready() + "/" + f.stale +
                        "/" + f.pending + "/" + f.waiting + "/" + f.acknowledged +
                        "/" + f.reading + "/" + f.wrongPeer + "/" + f.searching + "/" + f.wakeBoard +
                        "/" + f.detected + "/" + f.connecting + "/" + f.retrying +
                        "/" + f.recovery + "/" + extended + "/" + modeStatus + "/" + (modeClient != null);
                if (!key.equals(previous)) {
                    previous = key;
                    AppLog.info("Firmware phase=" + f.phase + " state=" + f.state + " ready=" + f.ready()
                            + " acknowledged=" + f.acknowledged + " stale=" + f.stale + " sent=" + f.sent + "/" + f.total
                            + " reported=" + (f.recognized() && !f.stale && !f.wrongPeer ? f.revision() : "unknown")
                            + " pending=" + f.pending + " waiting=" + f.waiting + " wrongPeer=" + f.wrongPeer);
                    if (f.customReady && !loggedImage && AppLog.session != null) {
                        AppLog.info("Bundled " + f.customVersion + " sha256=" + f.bundledHash);
                        loggedImage = true;
                    }
                    render(f);
                }
                if (f.state == 14 && f.total > 0) {
                    percent.setText(Math.min(100, f.sent * 100 / f.total) + "%");
                    bar.setMax(f.total);
                    bar.setProgress(f.sent);
                    bar.setContentDescription(f.sent + " of " + f.total + " blocks");
                }
                main.postDelayed(this, 100);
            }

            TextView action(String text, int cmd, boolean enabled) {
                TextView v = button(text, x -> send(cmd));
                boolean secondary = cmd == Firmware.CANCEL;
                v.setBackground(shape(enabled && !secondary ? MINT : EDGE, 10));
                v.setTextColor(!enabled ? MUTED : secondary ? INK : BG);
                v.setEnabled(enabled);
                return v;
            }

            LinearLayout section(boolean horizontal) {
                LinearLayout panel = box(horizontal);
                panel.setPadding(dp(16), dp(14), dp(16), dp(14));
                panel.setBackground(shape(PANEL, 14));
                space(body, 0, 8);
                body.addView(panel, -1, -2);
                return panel;
            }

            void choice(String name, String version, String detail, int cmd, boolean enabled) {
                boolean current = firmware.installed(version);
                boolean newer = firmware.updateAvailable(version);
                int tone = current ? MINT : newer ? GOLD : MUTED;
                LinearLayout panel = section(!compact), row = compact ? box(true) : panel, labels = box(false);
                if (compact) {
                    panel.setPadding(dp(10), dp(10), dp(10), dp(10));
                    panel.addView(row, -1, -2);
                }
                if (current || newer) {
                    GradientDrawable border = shape(current ? 0xff122f36 : 0xff332b24, 14);
                    border.setStroke(dp(1), current ? 0xff26736d : 0xff936e39);
                    panel.setBackground(border);
                }
                if (!compact) {
                    FrameLayout icon = new FrameLayout(a);
                    icon.setBackground(shape(current ? 0xff18504e : newer ? 0xff574125 : EDGE, 12));
                    icon.addView(new PreviewIcon(a, cmd == Firmware.CUSTOM ? "Chip" : "Shield", tone),
                            new FrameLayout.LayoutParams(dp(24), dp(24), Gravity.CENTER));
                    row.addView(icon, dp(44), dp(44));
                    space(row, 13, 0);
                }
                LinearLayout heading = box(!compact);
                heading.addView(label(name + (version.isEmpty() ? "" : " · " + version), compact ? 14 : 16,
                        current || newer ? tone : INK, true));
                if (current || newer) {
                    LinearLayout badge = box(true);
                    badge.setPadding(dp(7), dp(3), dp(8), dp(3));
                    badge.setBackground(shape(current ? 0xff18504e : 0xff574125, 8));
                    badge.addView(new PreviewIcon(a, current ? "Checked" : "Upgrade", tone), dp(14), dp(14));
                    space(badge, 4, 0);
                    badge.addView(label(current ? "Version match" : "Update available", compact ? 11 : 12, tone, true));
                    space(heading, compact ? 0 : 10, compact ? 4 : 0);
                    heading.addView(badge, -2, -2);
                }
                labels.addView(heading);
                LinearLayout caption = compact ? panel : labels;
                space(caption, 0, 3);
                caption.addView(label(detail, 13, MUTED, false));
                row.addView(labels, new LinearLayout.LayoutParams(0, -2, 1));
                space(row, 8, 0);
                String title = (newer ? "Update " : current ? "Reflash " : "Install ") + name;
                int ink = !enabled ? MUTED : current || newer ? BG : INK;
                LinearLayout button = box(true);
                button.setGravity(Gravity.CENTER);
                button.setBackground(shape(enabled && (newer || current) ? tone : EDGE, 11));
                if (!compact) {
                    button.addView(new PreviewIcon(a, newer ? "Upgrade" : current ? "Reflash" : "Place", ink),
                            dp(18), dp(18));
                    space(button, 7, 0);
                }
                button.addView(label(title, compact ? 13 : 14, ink, true));
                button.setContentDescription(title + " " + version);
                button.setOnClickListener(v -> send(cmd));
                button.setFocusable(true);
                button.setEnabled(enabled);
                row.addView(button, dp(compact ? 116 : 156), dp(48));
            }

            // Board, original card and NFC-V tag illustrations share the menu's vector palette.
            final class Artwork extends View {
                final boolean board, mixed;
                final Paint brush = new Paint(Paint.ANTI_ALIAS_FLAG);
                final int[] lights = {0xff56cbff, MINT, GOLD, 0xfff18c9e, 0xffbfa5ff};

                Artwork(boolean board, boolean mixed) {
                    super(a);
                    this.board = board;
                    this.mixed = mixed;
                }
                void rect(Canvas c, int color, float x, float y, float w, float h, float radius) {
                    brush.setColor(color);
                    c.drawRoundRect(x, y, x + w, y + h, radius, radius, brush);
                }
                void card(Canvas c, int x, boolean tag) {
                    c.save();
                    c.translate(x, 8);
                    c.rotate(tag ? 11 : -11, 25, 34);
                    rect(c, BG, 0, 0, 50, 68, 6);
                    rect(c, tag ? 0xffbd99ff : MINT, 2, 2, 46, 64, 5);
                    if (tag) {
                        rect(c, 0xff976de0, 7, 7, 36, 54, 3);
                        brush.setColor(0xff392661);
                        brush.setStrokeWidth(3);
                        brush.setStyle(Paint.Style.STROKE);
                        for (int r = 7; r <= 19; r += 6)
                            c.drawArc(15-r, 34-r, 15+r, 34+r, -43, 86, false, brush);
                        brush.setStyle(Paint.Style.FILL);
                    } else {
                        brush.setColor(0xff14334a);
                        c.drawCircle(25, 31, 15, brush);
                        for (int i = -2; i <= 2; i++) {
                            int h = 7 - Math.abs(i) * 3;
                            rect(c, MINT, 24 + i*4, 31-h, 2.5f, 2*h, 1);
                        }
                        rect(c, 0xff146973, 8, 8, 7, 2, 1);
                        rect(c, 0xff146973, 8, 56, 25, 2, 1);
                        rect(c, 0xff146973, 8, 60, 16, 2, 1);
                    }
                    c.restore();
                }
                @Override protected void onDraw(Canvas c) {
                    if (board) {
                        c.scale(getWidth()/148f, getHeight()/62f);
                        rect(c, 0xff42506c, 2, 7, 144, 46, 11);
                        rect(c, 0xff161f34, 6, 11, 136, 38, 7);
                        for (int i = 0; i < lights.length; i++) {
                            rect(c, 0xff33425e, 10+22*i, 14, 19, 28, 3);
                            rect(c, lights[i], 12+22*i, 44, 15, 3, 1.5f);
                        }
                        brush.setColor(MINT);
                        c.drawCircle(130, 30, 7, brush);
                        brush.setColor(BG);
                        c.drawCircle(130, 30, 4, brush);
                    } else {
                        c.scale(getWidth()/130f, getHeight()/84f);
                        card(c, mixed ? 21 : 40, false);
                        if (mixed) card(c, 60, true);
                    }
                }
            }

            void mode(LinearLayout options, boolean value, boolean confirmed) {
                boolean selected = value == extended;
                String name = value ? "Extended Compatibility" : "Maximum Performance";
                String caption = value ? "Originals first, then NFC-V copies. Scans can take longer."
                        : "Default for originals and Mode 3 copies. No extra scans.";
                String state = confirmed ? "Active" : "Saved";
                LinearLayout tile = box(compact), text = box(false), heading = box(true);
                tile.setPadding(dp(12), dp(11), dp(12), dp(12));
                GradientDrawable background = shape(selected ? 0xff12333a : PANEL, 15);
                background.setStroke(dp(1), selected ? MINT : EDGE);
                tile.setBackground(background);
                FrameLayout art = new FrameLayout(a);
                art.addView(new Artwork(false, value), new FrameLayout.LayoutParams(
                        dp(compact ? 66 : 86), dp(compact ? 43 : 56), Gravity.TOP | Gravity.CENTER_HORIZONTAL));
                if (selected) {
                    TextView badge = label("✓ " + state, 12, BG, true);
                    badge.setPadding(dp(8), dp(3), dp(8), dp(3));
                    badge.setBackground(shape(MINT, 7));
                    art.addView(badge, new FrameLayout.LayoutParams(-2, -2,
                            compact ? Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL : Gravity.TOP | Gravity.RIGHT));
                }
                RadioButton radio = new RadioButton(a);
                radio.setButtonTintList(ColorStateList.valueOf(selected ? MINT : MUTED));
                radio.setChecked(selected);
                radio.setClickable(false);
                radio.setFocusable(false);
                radio.setBackground(null);
                heading.addView(radio, -2, -2);
                heading.addView(label(name, compact ? 15 : 16, selected ? MINT : INK, true));
                text.addView(heading);
                TextView hint = label(caption, 13, MUTED, false);
                hint.setPadding(dp(32), 0, 0, 0);
                text.addView(hint);
                if (compact) {
                    tile.addView(text, new LinearLayout.LayoutParams(0, -2, 1));
                    space(tile, 6, 0);
                    tile.addView(art, dp(66), dp(selected ? 70 : 44));
                    options.addView(tile, -1, -2);
                } else {
                    tile.addView(art, -1, dp(61));
                    tile.addView(text, -1, -2);
                    options.addView(tile, new LinearLayout.LayoutParams(0, -2, 1));
                }
                tile.setContentDescription(name + (selected ? ", " + state : "") + ". " + caption);
                tile.setSelected(selected);
                tile.setOnClickListener(v -> savePlayback(value));
                tile.setFocusable(true);
                tile.setEnabled(modeClient == null);
            }

            void feature(LinearLayout parent, String name, String icon, String caption, int color, int tint) {
                boolean open = topic.equals(name);
                if (parent.getChildCount() > 0) space(parent, compact ? 0 : 8, compact ? 7 : 0);
                LinearLayout item = box(true);
                GradientDrawable bg = shape(open ? 0xff12333a : PANEL, 12);
                bg.setStroke(dp(1), open ? MINT : EDGE);
                item.setBackground(bg);
                int pad = dp(compact ? 11 : 7);
                item.setPadding(pad, dp(10), pad, dp(10));
                item.setMinimumHeight(dp(60));
                FrameLayout mark = new FrameLayout(a);
                mark.setBackground(shape(tint, 10));
                mark.addView(new PreviewIcon(a, icon, color),
                        new FrameLayout.LayoutParams(dp(18), dp(18), Gravity.CENTER));
                int side = dp(compact ? 32 : 28);
                item.addView(mark, side, side);
                space(item, 6, 0);
                LinearLayout labels = box(false);
                labels.addView(label(name, 14, INK, true));
                if (compact) labels.addView(label(caption, 13, MUTED, false));
                item.addView(labels, new LinearLayout.LayoutParams(0, -2, 1));
                space(item, 4, 0);
                PreviewIcon arrow = new PreviewIcon(a, "Chevron", open ? MINT : MUTED);
                if (open) arrow.setRotation(90);
                item.addView(arrow, dp(16), dp(16));
                item.setFocusable(true);
                item.setContentDescription(name + (open ? ", collapse" : ", expand"));
                item.setOnClickListener(v -> {
                    topic = open ? "" : name;
                    revealTopic = !open;
                    render(firmware);
                });
                if (compact) parent.addView(item, -1, -2);
                else parent.addView(item, new LinearLayout.LayoutParams(0, -2, 1));
            }

            void comparison(LinearLayout panel, String feature, String stock, String custom, boolean header) {
                LinearLayout row = box(true);
                if (!header) panel.addView(new Space(a), -1, dp(1));
                for (int i = 0; i < 3; i++) {
                    TextView cell = label(i == 0 ? feature : i == 1 ? stock : custom, 13,
                            header && i == 2 ? MINT : i == 1 ? MUTED : INK, header || i == 0);
                    cell.setBackgroundColor(i == 2 ? 0xff15343d : header ? 0xff2e354e : PANEL);
                    cell.setGravity(Gravity.TOP);
                    int pad = dp(compact ? 6 : 11);
                    cell.setPadding(pad, dp(9), pad, dp(9));
                    row.addView(cell, new LinearLayout.LayoutParams(0, -1, i == 0 ? 26 : i == 1 ? 21 : 53));
                }
                panel.addView(row, -1, -2);
            }

            void detail(LinearLayout panel, String title, String text) {
                space(panel, 0, 10);
                panel.addView(label(title, 14, INK, true));
                panel.addView(label(text, 14, MUTED, false));
            }

            void features(Firmware f) {
                body.addView(label("What Custom adds", 17, INK, true));
                space(body, 0, 10);
                LinearLayout links = box(!compact);
                feature(links, "Clone Card", "Copy", "Write and verify a compatible tag", MINT, 0xff123e41);
                feature(links, "Mixed stacks", "Series", "Originals and copies in all five slots", 0xffc2a6ff, 0xff352d55);
                feature(links, "Reader fixes", "Reader", "Card detection and repeat stack reads", 0xff8cbfff, 0xff233753);
                feature(links, "Compare Firmwares", "Compare", "See Stock and Custom side by side", GOLD, 0xff4b3f31);
                body.addView(links, -1, -2);
                if (topic.isEmpty()) return;
                LinearLayout panel = section(false);
                if (topic.equals("Compare Firmwares")) {
                    panel.setPadding(0, 0, 0, 0);
                    panel.setBackground(shape(EDGE, 12));
                    panel.setClipToOutline(true);
                    comparison(panel, "Feature", "Stock " + Firmware.STOCK_VERSION,
                            "Custom " + f.customVersion, true);
                    comparison(panel, "Original cards", "212 kbps", "212 kbps. No extra scans in Maximum Performance.", false);
                    comparison(panel, "NFC-V play", "No", "Use Extended Compatibility for ISO 15693 copies.", false);
                    comparison(panel, "Stacking", "Mode 3 only", "Mix originals and NFC-V copies in all five slots. Add one card at a time.", false);
                    comparison(panel, "Clone Card", "No", "Review one tag, confirm the overwrite and verify the saved card ID.", false);
                    comparison(panel, "Reader fixes", "—", "Last-moment replies count. Repeat reads preserve stack order. Nine-card lists use fewer Bluetooth bytes.", false);
                    return;
                }
                panel.addView(label(topic, 16, MINT, true));
                if (topic.equals("Clone Card")) {
                    detail(panel, "Choose a card", "In Swaps, long-press a card for details and choose Clone Card.");
                    detail(panel, "Review one writable tag", "Clear the board and place one tag in the center. "
                            + "Use ICODE ILT, ILT-M or a compatible ISO 15693 (NFC-V) tag with a writable four-byte block 1.");
                    detail(panel, "Confirm the overwrite", "Existing data can be lost. Keep the tag still until Golden verifies the saved card ID. "
                            + "Choose Extended Compatibility to play NFC-V copies.");
                } else if (topic.equals("Mixed stacks")) {
                    detail(panel, "Use Extended Compatibility", "Mix originals and NFC-V copies in any of the five slots. The board checks for originals first.");
                    detail(panel, "Add cards one at a time", "Wait for the game to recognize each card. If you place a whole stack at once, the board cannot tell which card is on top.");
                    detail(panel, "Lift the top card", "The previous card should play again. Reliable stack depth still needs testing on a board.");
                } else {
                    detail(panel, "Last-moment replies count", "The board accepts a valid reply on its last check before timeout. Original cards use the same radio speed as Stock.");
                    detail(panel, "Stack order stays intact", "When the game requests the same stack again, the board keeps the full order without duplicating the top card.");
                    detail(panel, "Shorter Bluetooth replies", "For nine-card lists, the board sends only the remaining data in the final packet.");
                }
            }

            void render(Firmware f) {
                body.removeAllViews();
                if (f.phase != Firmware.IDLE) {
                    scrollTo(0, 0);
                    revealTopic = false;
                }
                if (bar.getParent() != null) ((ViewGroup) bar.getParent()).removeView(bar);
                boolean running = f.phase == Firmware.TRANSFER || f.phase == Firmware.VERIFY;
                boolean known = !f.stale && !f.wrongPeer && !running && !f.version.isEmpty();
                String title = "Board firmware";
                String subtitle = known ? "Installed  ·  " + f.revision() + "   /   " + f.match()
                        : "Connect a board to check its version.";
                if (f.stale) subtitle = f.active() ? "Update status unavailable. Keep the board on."
                        : "Waiting for the game’s board reader…";
                else if (running) subtitle = "Keep the board on and your device nearby.";
                else if (f.searching || f.connecting) subtitle = f.connectionHint();
                else if (f.reading) subtitle = "Reading the version from the board…";
                else if (f.pending) subtitle = "Waiting for the board…";
                else if (known && f.phase == Firmware.IDLE && !f.ready() && f.recognized())
                    subtitle = "Waiting for the board to be ready…";
                if (f.phase == Firmware.IDLE) {
                    boolean connected = known && f.ready();
                    LinearLayout header = box(!compact || connected);
                    if (!compact) {
                        header.addView(new Artwork(true, false), dp(90), dp(38));
                        space(header, 12, 0);
                    }
                    header.addView(label(title, compact ? 18 : 21, INK, true), -2, -2);
                    TextView report = label(connected ? "●  Connected  ·  Reports " + f.revision() : subtitle,
                            compact ? 12 : 13, connected ? MINT : MUTED, false);
                    if (compact && !connected) header.addView(report);
                    else {
                        space(header, 8, 0);
                        report.setGravity(Gravity.RIGHT | Gravity.CENTER_VERTICAL);
                        header.addView(report, new LinearLayout.LayoutParams(0, -2, 1));
                    }
                    body.addView(header, -1, -2);
                    String detail = f.customFailed ? "File missing or damaged" :
                            f.customReady ? "Clone Card, NFC-V playback and reader fixes" : "Checking file…";
                    boolean ready = f.ready() && modeClient == null;
                    choice("Custom", f.customVersion, detail, Firmware.CUSTOM, ready && f.customReady);
                    choice("Stock", Firmware.STOCK_VERSION, "Original DropMix firmware", Firmware.STOCK, ready);
                    space(body, 0, 17);
                    body.addView(label("Switch gameplay mode", 17, INK, true));
                    space(body, 0, 3);
                    boolean stock = f.installed(Firmware.STOCK_VERSION);
                    boolean confirmed = modeConfirmed && connected && !stock && modeLink == Firmware.unityGatt();
                    body.addView(label(stock ? "Stock reads Mode 3 only. Save a preference for Custom firmware."
                            : "Select a mode to save it in Golden and apply it to the connected board.", 13, MUTED, false));
                    space(body, 0, 10);
                    LinearLayout modes = box(!compact);
                    mode(modes, false, confirmed);
                    space(modes, compact ? 0 : 12, compact ? 10 : 0);
                    mode(modes, true, confirmed);
                    body.addView(modes, -1, -2);
                    space(body, 0, 8);
                    String status = stock ? "Saved in Golden · Requires Custom firmware"
                            : !connected ? "Saved in Golden · Waiting for a board"
                            : confirmed ? (extended ? "Extended Compatibility" : "Maximum Performance")
                                + " saved in Golden and confirmed by the board."
                            : modeConfirmed ? "Saved in Golden · Waiting for confirmation" : modeStatus;
                    body.addView(label((confirmed ? "✓  " : "") + status, 13, MUTED, false));
                    space(body, 0, 15);
                    View rule = new View(a);
                    rule.setBackgroundColor(EDGE);
                    body.addView(rule, -1, Math.max(1, dp(1)));
                    space(body, 0, 10);
                    features(f);
                    return;
                }
                body.addView(label(title, 20, INK, true));
                boolean confirmed = f.versionConfirmed();
                if (!confirmed) body.addView(label(subtitle, 14, known && f.recognized() ? MINT : MUTED, false));
                LinearLayout panel = section(false);
                boolean retrying = running && f.recovery == Firmware.RETRY_ACTIVE;
                if (!confirmed) panel.addView(label(retrying ? f.choice() + "  ·  Retry 1 of 1" : f.choice(), 14,
                        retrying ? GOLD : MINT, true));
                boolean enable = !f.pending && !f.stale;
                if (f.phase == Firmware.ANYWAY || f.phase == Firmware.PROMPT) {
                    boolean extra = f.phase == Firmware.ANYWAY;
                    panel.addView(label(extra ? "Update anyway?" : "Install " + f.choice() + "?", 19, INK, true));
                    panel.addView(label(extra ? "The selected firmware is not newer than the installed version."
                            : "Keep the board on and the app open until the update finishes.", 14, MUTED, false));
                    space(panel, 0, 12);
                    LinearLayout buttons = box(true);
                    grow(buttons, action("Cancel", Firmware.CANCEL, enable), 1);
                    space(buttons, 8, 0);
                    grow(buttons, action(extra ? "Continue" : "Confirm",
                            extra ? Firmware.ACCEPT : Firmware.CONFIRM, enable), 1);
                    panel.addView(buttons, -1, dp(44));
                } else if (running) {
                    LinearLayout status = box(true);
                    status.addView(label(f.stale ? "Waiting for update status…" : f.progress(),
                            18, f.wakeBoard && !f.stale ? GOLD : INK, true),
                            new LinearLayout.LayoutParams(0, -2, 1));
                    panel.addView(status, -1, -2);
                    if (f.state == 14 && !f.stale && f.total > 0) {
                        if (percent.getParent() != null) ((ViewGroup) percent.getParent()).removeView(percent);
                        status.addView(percent, -2, -2);
                        panel.addView(bar, -1, dp(20));
                    }
                } else {
                    AppLog.info("Firmware result phase=" + f.phase + " acknowledged=" + f.acknowledged
                            + " running=" + (f.recognized() && !f.stale && !f.wrongPeer ? f.revision() : "unknown"));
                    if (confirmed) {
                        GradientDrawable glow = new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,
                                new int[]{0xff123b41, PANEL});
                        glow.setCornerRadius(dp(14));
                        glow.setStroke(dp(1), 0xff26736d);
                        panel.setBackground(glow);
                        LinearLayout row = box(true);
                        TextView version = label(f.revision(), 32, MINT, true);
                        version.setLetterSpacing(.04f);
                        version.setShadowLayer(dp(9), 0, 0, 0x6656e6d2);
                        version.setContentDescription("Running " + f.revision());
                        row.addView(version, -2, -2);
                        space(row, 14, 0);
                        row.addView(new PreviewIcon(a, "Checked", GOLD), dp(20), dp(20));
                        space(row, 6, 0);
                        row.addView(label(f.acknowledged ? f.result() : "Version confirmed", 17, INK, true),
                                new LinearLayout.LayoutParams(0, -2, 1));
                        if (!compact) row.addView(new Artwork(true, false), dp(104), dp(44));
                        panel.addView(row, -1, -2);
                        if (!f.acknowledged) {
                            space(panel, 0, 6);
                            panel.addView(label(f.result(), 14, INK, false));
                        }
                        version.setScaleX(.85f);
                        version.setScaleY(.85f);
                        version.animate().scaleX(1).scaleY(1).setDuration(280).start();
                    } else panel.addView(label(f.result(), 17, INK, true));
                    space(panel, 0, 10);
                    panel.addView(action("Back to firmware", Firmware.RESET, enable), -1, dp(44));
                }
            }
        }

        void hideKeyboard() {
            if (query == null) return;
            query.clearFocus();
            ((InputMethodManager) a.getSystemService(INPUT_METHOD_SERVICE))
                    .hideSoftInputFromWindow(query.getWindowToken(), 0);
        }
        TextView line(String text, int size, int color, boolean bold) {
            TextView v = label(text, size, color, bold);
            v.setMaxLines(1);
            v.setEllipsize(TextUtils.TruncateAt.END);
            v.setIncludeFontPadding(false);
            return v;
        }
        int tint(Swaps.Card card) {
            switch (card.type) {
                case "Lead": return 0xffffd160;
                case "Loop": return 0xffff929e;
                case "Beat": return 0xff80c9ff;
                case "Bass": return 0xff79efab;
                default: return 0xfff8faff;
            }
        }
        CharSequence colorWild(CharSequence text) {
            int at = text.toString().indexOf("Wild");
            if (at < 0) return text;
            int[] colors = {0xffffd160, 0xffff929e, 0xff80c9ff, 0xff79efab};
            SpannableStringBuilder result = new SpannableStringBuilder(text);
            for (int i = 0; i < 4; i++) result.setSpan(new ForegroundColorSpan(colors[i]),
                    at + i, at + i + 1, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            return result;
        }
        TextView partLine(Swaps.Card card, String text, int size) {
            TextView part = line("", size, tint(card), true);
            part.setText(colorWild(text));
            return part;
        }
        String code(Swaps.Card c) { return c.playlist + "  ·  " + c.id; }
        String describe(Swaps.Card c) {
            return c.title + ", " + c.artist + ", " + c.type + ", power " + c.power + ", " + code(c);
        }
        void round(View v, int color, int radius) {
            v.setBackground(shape(color, radius));
            v.setClipToOutline(true);
        }
        void overlay(FrameLayout frame, View child, int gravity, int width, int height, int inset) {
            FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(width, height, gravity);
            p.setMargins(dp(inset), dp(inset), dp(inset), dp(inset));
            frame.addView(child, p);
        }

        String instrument(Swaps.Card card) {
            return card.fx() || "Wild".equals(card.type) ? card.type : card.instruments;
        }
        void cardFrame(View face, Swaps.Card card, int radius) {
            if ("Wild".equals(card.type)) {
                GradientDrawable rainbow = new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,
                        new int[]{0xffffd160, 0xffff929e, 0xff80c9ff, 0xff79efab});
                rainbow.setCornerRadius(dp(radius));
                face.setBackground(rainbow);
            } else face.setBackground(shape(tint(card), radius));
            face.setClipToOutline(true);
        }

        // The picker, comparison and saved swaps share one upright card.
        // Only the picker needs space for a remove button in the corner.
        class Face extends LinearLayout {
            final LinearLayout strip = box(true);
            final PreviewIcon mark = new PreviewIcon(a, "", BG), bars = new PreviewIcon(a, "", BG);
            final TextView part = line("", 11, BG, true), power = line("", 11, BG, true);
            final FrameLayout picture = new FrameLayout(a);
            final Cover art = new Cover(a);
            final TextView name, detail, sub = line("", 11, MUTED, false);

            Face(int cardWidth, boolean removable) {
                super(a);
                setOrientation(VERTICAL);
                boolean slot = cardWidth > 0, small = slot && cardWidth < dp(89);
                boolean comparing = slot && !removable, large = comparing && cardWidth >= dp(155);
                int edge = dp(large ? 3 : slot && !small ? 2 : 1);
                int icon = dp(large ? 20 : small ? 12 : slot ? 15 : 13);
                setPadding(edge, 0, edge, edge);
                int pad = dp(large ? 7 : small ? 2 : 4);
                strip.setPadding(pad, 0, removable ? dp(14) : pad, 0);
                size(part, large ? 15 : small ? 10 : 11);
                size(power, large ? 15 : small ? 10 : 11);
                int caption = large ? 13 : small ? 10 : 11;
                size(sub, caption);
                strip.addView(mark, icon, icon);
                part.setPadding(dp(small ? 2 : 3), 0, 0, 0);
                grow(strip, part, 1);
                strip.addView(power);
                LayoutParams p = new LayoutParams(icon, icon);
                p.leftMargin = dp(3);
                strip.addView(bars, p);
                addView(strip, -1, dp(large ? 30 : small ? 17 : 20));
                picture.addView(art, -1, -1);
                grow(this, picture, 1);

                LinearLayout footer = box(false);
                float r = dp(8) - edge;
                GradientDrawable black = shape(0xff000000, 0);
                black.setCornerRadii(new float[]{0, 0, 0, 0, r, r, r, r});
                footer.setBackground(black);
                footer.setPadding(pad, dp(1), pad, dp(slot && !small ? 3 : 1));
                name = line("", large ? 16 : small ? 11 : slot ? 13 : 12, INK, true);
                name.setMaxLines(comparing ? 2 : 1);
                footer.addView(name, -1, comparing ? -2 : dp(small ? 14 : 16));
                detail = slot ? line("", caption, MUTED, false) : null;
                int row = dp(large ? 17 : small ? 12 : 14);
                if (slot) {
                    footer.addView(detail, -1, row);
                    sub.setTextColor(MINT);
                    for (TextView text : new TextView[]{name, detail, sub}) text.setGravity(Gravity.CENTER);
                }
                sub.setEllipsize(TextUtils.TruncateAt.MIDDLE);
                footer.addView(sub, -1, row);
                // Center short captions as a group without shifting the art
                // when the other printed title wraps to a second line.
                addView(footer, -1, comparing ? dp(large ? 78 : small ? 54 : 64) : -2);
            }
            @Override protected void onMeasure(int w, int h) {
                int minWidth = dp(detail == null ? 84 : 90) + strip.getPaddingRight();
                bars.setVisibility(power.length() == 0 || MeasureSpec.getSize(w) < minWidth ? GONE : VISIBLE);
                super.onMeasure(w, h);
            }
            void bind(Swaps.Card card) { bind(card, card.artist); }
            void bind(Swaps.Card card, String caption) {
                if (!card.type.contentEquals(part.getText())) cardFrame(this, card, 8);
                mark.bind(instrument(card));
                part.setText(card.type);
                power.setText("P" + card.power);
                bars.bind(card.power);
                art.bind(card);
                name.setText(card.title);
                if (detail != null) detail.setText(caption);
                sub.setText(card.playlist + " · #" + card.number);
            }
        }
        void picker() {
            tab(true);
            Split row = new Split(12, 1.65f, 1.25f) {
                @Override boolean stacked(int w, int h) { return w < dp(480) || h > w; }
            };
            // A baseline pass measures the weighted grid at temporary widths.
            // Each column count change resets GridView when artwork arrives.
            row.setBaselineAligned(false);
            LinearLayout left = box(false), right = new LinearLayout(a) {
                @Override protected void onMeasure(int w, int h) {
                    // Keep enough height for both the remove button and badge.
                    boolean shortPanel = MeasureSpec.getSize(h) < dp(255);
                    pickerHint.setVisibility(shortPanel && second != null ? GONE : VISIBLE);
                    step.setVisibility(MeasureSpec.getSize(h) < dp(213) ? GONE : VISIBLE);
                    super.onMeasure(w, h);
                }
            };
            right.setOrientation(LinearLayout.VERTICAL);
            grow(content, row, 1);
            row.addView(left);
            row.addView(right);
            LinearLayout options = box(true), search = box(true);
            LinearLayout filters = new LinearLayout(a) {
                @Override protected void onMeasure(int w, int h) {
                    boolean narrow = MeasureSpec.getSize(w) < dp(378);
                    setOrientation(narrow ? VERTICAL : HORIZONTAL);
                    LinearLayout.LayoutParams field = (LayoutParams) search.getLayoutParams();
                    field.width = narrow ? -1 : 0;
                    field.weight = narrow ? 0 : 1;
                    LinearLayout.LayoutParams controls = (LayoutParams) options.getLayoutParams();
                    controls.width = narrow ? -1 : -2;
                    controls.leftMargin = narrow ? 0 : dp(5);
                    controls.topMargin = narrow ? dp(4) : 0;
                    super.onMeasure(w, h);
                }
            };
            search.setBackground(shape(PANEL, 10));
            query = new EditText(a);
            size(query, 14);
            query.setTextColor(INK);
            query.setSingleLine(true);
            query.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
            query.setHint("Song, artist or ID");
            query.setHintTextColor(MUTED);
            query.setBackground(null);
            query.setPadding(dp(12), 0, 0, 0);
            query.setImeOptions(EditorInfo.IME_ACTION_SEARCH | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
            query.setOnEditorActionListener((v, action, e) -> { hideKeyboard(); return true; });
            grow(search, query, 1);
            TextView clear = button("×", v -> { query.setText(""); hideKeyboard(); });
            size(clear, 20);
            clear.setContentDescription("Clear search");
            clear.setVisibility(View.GONE);
            search.addView(clear);
            filters.addView(search, 0, dp(40));
            compatible = new CheckBox(a);
            compatible.setText("Compatible only");
            compatible.setTextColor(INK);
            compatible.setButtonTintList(ColorStateList.valueOf(MINT));
            size(compatible, 12);
            compatible.setOnCheckedChangeListener((v, on) -> filter());
            options.addView(compatible, -2, -1);
            space(options, 8, 0);
            grow(options, new Space(a), 1);
            setButton = button("", v -> browseSets(false));
            setButton.setTextColor(MINT);
            size(setButton, 13);
            setButton.setPadding(dp(5), 0, dp(5), 0);
            options.addView(setButton, dp(130), -1);
            filters.addView(options, -2, dp(40));
            left.addView(filters, -1, -2);
            space(left, 0, 8);
            list = new CardGrid();
            results = new Results();
            list.setOnItemClickListener((parent, v, pos, id) -> select(results.getItem(pos)));
            list.setOnItemLongClickListener((parent, v, pos, id) -> {
                preview(results.getItem(pos), true);
                return true;
            });
            grow(left, list, 1);
            LinearLayout empty = box(false);
            empty.setGravity(Gravity.CENTER);
            empty.addView(label("No matching cards", 14, MUTED, false));
            space(empty, 0, 10);
            expandSearch = button("", v -> {
                if (setName == null) query.setText("");
                else { setName = null; filter(); }
                hideKeyboard();
            });
            expandSearch.setTextColor(MINT);
            empty.addView(expandSearch);
            grow(left, empty, 1);
            list.setEmptyView(empty);
            list.setAdapter(results);
            right.setBackground(shape(0xff171c30, 14));
            right.setPadding(0, dp(6), 0, dp(10));
            step = line("", 14, INK, true);
            step.setPadding(dp(10), 0, dp(10), 0);
            right.addView(step, -1, dp(29));
            space(right, 0, 4);
            slots = new Fitted() {
                @Override View build(int w, int h) {
                    return cardSlots(new PairSize(w, h, density));
                }
            };
            grow(right, slots, 1);
            pickerHint = label("", 12, MUTED, false);
            pickerHint.setGravity(Gravity.CENTER);
            right.addView(pickerHint, -1, dp(36));
            commit = button("Compare cards", v -> {
                if (first != null && second != null) compare(first, second, true);
            });
            LinearLayout.LayoutParams action = new LinearLayout.LayoutParams(-1, dp(42));
            action.leftMargin = action.rightMargin = dp(10);
            right.addView(commit, action);
            query.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
                public void onTextChanged(CharSequence s, int start, int before, int count) {}
                public void afterTextChanged(Editable s) {
                    clear.setVisibility(s.length() == 0 ? View.GONE : View.VISIBLE);
                    filter();
                }
            });
            filter();
            refresh();
        }
        void grid(GridView g) {
            g.setNumColumns(GridView.AUTO_FIT);
            g.setSelector(new ColorDrawable(0x3356e6d2));
            g.setHorizontalSpacing(dp(8));
            g.setVerticalSpacing(dp(8));
            g.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);
            g.setVerticalScrollBarEnabled(true);
        }
        final class CardGrid extends GridView {
            CardSize tiles;
            CardGrid() {
                super(a);
                grid(this);
                setScrollBarStyle(SCROLLBARS_OUTSIDE_INSET);
                setPaddingRelative(0, 0, dp(4), 0);
            }
            @Override protected void onMeasure(int w, int h) {
                tiles = new CardSize(MeasureSpec.getSize(w), MeasureSpec.getSize(h), density);
                setNumColumns(tiles.columns);
                setFastScrollAlwaysVisible(getCount() > tiles.capacity);
                super.onMeasure(w, h);
            }
        }
        void select(Swaps.Card card) {
            hideKeyboard();
            if (card == first || card == second) { remove(card); return; }
            if (second != null) {
                Toast.makeText(a, "Remove a selected card with × first.", Toast.LENGTH_SHORT).show();
                return;
            }
            if (first == null) first = card;
            else second = card;
            if (second == null && query.length() != 0) query.setText("");
            refresh();
            if (second != null) compare(first, second, true);
        }
        void remove(Swaps.Card card) {
            if (card == first) first = second;
            second = null;
            refresh();
        }
        void filter() {
            expandSearch.setText(setName == null ? "Clear search" : "Search all 440 cards");
            String[] terms = Swaps.Card.terms(query.getText().toString());
            results.items.clear();
            Collection<Swaps.Card> source = setName == null ? swaps.cards.values() : swaps.sets.get(setName);
            Swaps.Card partner = compatible.isChecked() ? first : null;
            for (Swaps.Card c : source) if (c.matches(terms, partner)) results.items.add(c);
            setButton.setText((setName == null ? "All sets" : setName) + " (" + results.getCount() + ")  ▾");
            results.notifyDataSetChanged();
            if (!results.items.isEmpty()) list.setSelection(0);
        }
        void refresh() {
            slots.rebuild();
            step.setText(first == null ? "Choose two cards" :
                    second == null ? "Choose a second card" : "Your swap");
            pickerHint.setText(second == null ? "Tap to choose. Long-press for card details."
                    : "Use × to remove a card before replacing it.");
            commit.setVisibility(second == null ? View.GONE : View.VISIBLE);
            commit.setBackground(shape(MINT, 10));
            commit.setTextColor(BG);
            if (compatible.isChecked()) filter();
            else results.notifyDataSetChanged();
        }

        View cardSlots(PairSize size) {
            FrameLayout stage = new FrameLayout(a), pair = new FrameLayout(a);
            int width = size.width + 2 * size.inset, height = size.height + 2 * size.inset;
            overlay(stage, pair, Gravity.CENTER, size.stack ? width : width + size.width + size.gap,
                    size.stack ? height + size.height + size.gap : height, 0);
            View arrow = new PreviewIcon(a, "Swap", MINT);
            if (size.stack) arrow.setRotation(90);
            overlay(pair, arrow, Gravity.CENTER, size.gap, size.gap, 0);
            for (int i = 0; i < 2; i++) {
                Swaps.Card card = i == 0 ? first : second;
                FrameLayout slot = new FrameLayout(a);
                overlay(pair, slot, i == 0 ? Gravity.TOP | Gravity.LEFT : Gravity.BOTTOM | Gravity.RIGHT,
                        width, height, 0);
                if (card == null) {
                    LinearLayout item = box(false);
                    item.setGravity(Gravity.CENTER);
                    overlay(slot, item, Gravity.CENTER, size.width, size.height, 0);
                    boolean next = i == 0 || first != null;
                    GradientDrawable border = shape(PANEL, 10);
                    border.setStroke(dp(1), next ? 0xff518b92 : EDGE, dp(5), dp(4));
                    item.setBackground(border);
                    TextView plus = label("+", 24, next ? MINT : MUTED, false);
                    plus.setGravity(Gravity.CENTER);
                    plus.setBackground(shape(next ? 0xff164148 : EDGE, 18));
                    item.addView(plus, dp(36), dp(36));
                    space(item, 0, 8);
                    TextView prompt = label(i == 0 ? "First card" : "Second card",
                            size.width < dp(80) ? 10 : 12, MUTED, true);
                    prompt.setGravity(Gravity.CENTER);
                    item.addView(prompt);
                    item.setOnClickListener(v -> {
                        query.requestFocus();
                        ((InputMethodManager) a.getSystemService(INPUT_METHOD_SERVICE))
                                .showSoftInput(query, InputMethodManager.SHOW_IMPLICIT);
                    });
                } else {
                    Face face = new Face(size.width, true);
                    face.bind(card);
                    face.setContentDescription("Preview " + describe(card));
                    face.setOnClickListener(v -> preview(card, true));
                    overlay(slot, face, Gravity.CENTER, size.width, size.height, 0);
                    // Keep a generous touch target around the small corner button.
                    TextView close = button("×", v -> remove(card));
                    int pad = dp(18);
                    GradientDrawable circle = shape(BG, 12);
                    circle.setStroke(dp(1), MUTED);
                    close.setBackground(new InsetDrawable(circle, pad, 0, 0, pad));
                    close.setPadding(pad, 0, 0, pad);
                    close.setIncludeFontPadding(false);
                    size(close, 17);
                    close.setContentDescription("Remove " + card.title);
                    overlay(slot, close, Gravity.TOP | Gravity.RIGHT, dp(40), dp(40), 0);
                }
            }
            return stage;
        }

        final class Tile extends Face {
            final TextView state = line("", 11, BG, true);
            Tile() {
                super(0, false);
                state.setPadding(dp(5), dp(2), dp(5), dp(2));
                overlay(picture, state, Gravity.TOP | Gravity.RIGHT, -2, -2, 4);
            }
            void bind(Swaps.Card card, CardSize tiles) {
                setLayoutParams(new AbsListView.LayoutParams(-1, tiles.height));
                strip.getLayoutParams().height = tiles.header;
                name.setMaxLines(tiles.titleLines);
                name.getLayoutParams().height = dp(16 * tiles.titleLines);
                super.bind(card);
                boolean picked = card == first || card == second, busy = !picked && swaps.used(card.cti);
                state.setVisibility(picked || busy ? VISIBLE : GONE);
                state.setText(busy ? "In use" : card == first ? "✓ 1" : "✓ 2");
                state.setBackground(shape(busy ? GOLD : MINT, 5));
                name.setTextColor(picked ? MINT : INK);
                setContentDescription(describe(card) + (busy ? ", in use" : picked ? ", selected" : ""));
            }
        }
        final class Results extends BaseAdapter {
            final ArrayList<Swaps.Card> items = new ArrayList<>();
            public int getCount() { return items.size(); }
            public Swaps.Card getItem(int i) { return items.get(i); }
            public long getItemId(int i) { return i; }
            public View getView(int i, View old, ViewGroup parent) {
                Tile tile = old == null ? new Tile() : (Tile) old;
                tile.bind(getItem(i), ((CardGrid) parent).tiles);
                return tile;
            }
        }

        Dialog sheet(View root) {
            return sheet(root, new Dialog(a, android.R.style.Theme_Material_NoActionBar_Fullscreen));
        }
        Dialog sheet(View root, Dialog sheet) {
            root.setBackgroundColor(BG);
            root.setPadding(dp(16), dp(10), dp(16), dp(12));
            sheet.setContentView(new Viewport(root));
            sheet.getWindow().getDecorView().setSystemUiVisibility(
                    dialog.getWindow().getDecorView().getSystemUiVisibility());
            return sheet;
        }
        Cover symbolView(int radius, int inset) {
            Cover symbol = new Cover(a);
            round(symbol, 0xff000000, radius);
            int pad = dp(inset);
            symbol.setPadding(pad, pad, pad, pad);
            return symbol;
        }
        Cover symbol(Swaps.Card front) {
            Cover symbol = symbolView(8, 4);
            symbol.load("@" + front.icon);
            return symbol;
        }
        void browseSets(boolean whole) {
            hideConflicts();
            if (setPicker != null) {
                setPicker.back();
                return;
            }
            hideKeyboard();
            setPicker = new SetPicker(whole);
            pages.getChildAt(0).setVisibility(View.GONE);
            pages.addView(setPicker, -1, -1);
        }

        // Keep the grid attached during review so Back restores the filter,
        // scroll position and first pick, even when opened over another review.
        final class SetPicker extends LinearLayout {
            final boolean whole;
            final LinearLayout previousComparison = comparison;
            Swaps.Card from;
            int tileHeight;
            final GridView sets = new GridView(a) {
                @Override protected void onMeasure(int w, int h) {
                    tileHeight = setTileHeight(MeasureSpec.getSize(h), density);
                    super.onMeasure(w, h);
                }
            };
            final ArrayList<List<Swaps.Card>> visible = new ArrayList<>();
            final TextView caption = line("", 20, INK, true);
            final LinearLayout heading = box(true);
            final TextView back = button("Back", v -> back());

            SetPicker(boolean whole) {
                super(a);
                this.whole = whole;
                setOrientation(VERTICAL);
                setBackgroundColor(BG);
                setPadding(dp(16), dp(10), dp(16), dp(12));
                grow(heading, caption, 1);
                LinearLayout buttons = box(true);
                if (whole) buttons.addView(back);
                else {
                    TextView all = button("All " + swaps.cards.size() + " cards", v -> filterBy(null));
                    all.setTextColor(MINT);
                    buttons.addView(all);
                }
                space(buttons, 10, 0);
                buttons.addView(button(whole ? "Cancel" : "Back", v -> close()));
                LinearLayout header = new LinearLayout(a) {
                    @Override protected void onMeasure(int w, int h) {
                        boolean narrow = MeasureSpec.getSize(w) < dp(430);
                        size(caption, narrow ? 17 : 20);
                        setOrientation(narrow ? VERTICAL : HORIZONTAL);
                        LayoutParams p = (LayoutParams) heading.getLayoutParams();
                        p.width = narrow ? -1 : 0;
                        p.weight = narrow ? 0 : 1;
                        super.onMeasure(w, h);
                    }
                };
                header.setGravity(Gravity.RIGHT);
                header.addView(heading, 0, dp(42));
                header.addView(buttons, -2, dp(42));
                addView(header, -1, -2);
                space(this, 0, 8);
                HorizontalScrollView rail = new HorizontalScrollView(a);
                LinearLayout chips = box(true);
                rail.addView(chips, -2, -1);
                addView(rail, -1, dp(38));
                space(this, 0, 10);
                grid(sets);
                sets.setColumnWidth(dp(222));
                BaseAdapter adapter = new BaseAdapter() {
                    public int getCount() { return visible.size(); }
                    public List<Swaps.Card> getItem(int i) { return visible.get(i); }
                    public long getItemId(int i) { return i; }
                    public View getView(int i, View old, ViewGroup parent) {
                        SetTile tile = old == null ? new SetTile() : (SetTile) old;
                        tile.setLayoutParams(new AbsListView.LayoutParams(-1, tileHeight));
                        tile.bind(getItem(i));
                        return tile;
                    }
                };
                sets.setAdapter(adapter);
                sets.setOnItemClickListener((parent, v, pos, id) -> pick(visible.get(pos).get(0)));
                grow(this, sets, 1);
                for (String group : new String[]{"All sets", "Starter", "Playlist", "Discovery",
                        "Season 1", "Season 2", "Special"}) {
                    TextView chip = button(group, v -> {
                        for (int i = 0; i < chips.getChildCount(); i++) {
                            View child = chips.getChildAt(i);
                            if (!(child instanceof TextView)) continue;
                            child.setBackground(shape(child == v ? MINT : PANEL, 18));
                            ((TextView) child).setTextColor(child == v ? BG : MUTED);
                        }
                        visible.clear();
                        for (List<Swaps.Card> set : swaps.sets.values()) {
                            for (Swaps.Card c : set) {
                                if (group.equals("All sets") || group.equals("Season " + c.season)
                                        || group.equals(c.category) || (group.equals("Special") && c.category.equals("Promo"))) {
                                    visible.add(set);
                                    break;
                                }
                            }
                        }
                        adapter.notifyDataSetChanged();
                        sets.setSelection(0);
                    });
                    size(chip, 13);
                    chip.setPadding(dp(9), 0, dp(9), 0);
                    chips.addView(chip, -2, -1);
                    space(chips, 6, 0);
                }
                selectFirst(null);
                chips.getChildAt(0).performClick();
            }

            void selectFirst(Swaps.Card card) {
                from = card;
                back.setVisibility(card == null ? GONE : VISIBLE);
                caption.setText(!whole ? "Browse sets" : card == null ? "Choose the first set"
                        : "Swap " + card.playlist + " with…");
                if (heading.getChildCount() > 1) heading.removeViewAt(0);
                if (card != null) {
                    LayoutParams p = new LayoutParams(dp(40), dp(40));
                    p.rightMargin = dp(10);
                    heading.addView(symbol(card), 0, p);
                }
                for (int i = 0; i < sets.getChildCount(); i++) ((SetTile) sets.getChildAt(i)).update();
            }
            void pick(Swaps.Card card) {
                if (!whole) filterBy(card.playlist);
                else if (from == card) selectFirst(null);
                else if (from == null) selectFirst(card);
                else {
                    compareSets(swaps.match(from.playlist, card.playlist), true);
                    setVisibility(GONE);
                    pages.getChildAt(0).setVisibility(VISIBLE);
                }
            }
            void filterBy(String name) {
                setName = name;
                query.setText("");
                close();
            }
            void back() {
                if (getVisibility() == GONE) {
                    showComparison(previousComparison);
                    pages.getChildAt(0).setVisibility(GONE);
                    setVisibility(VISIBLE);
                } else if (from == null) close();
                else selectFirst(null);
            }
            void close() {
                pages.removeView(this);
                pages.getChildAt(0).setVisibility(VISIBLE);
                setPicker = null;
            }

            final class SetTile extends LinearLayout {
                final Cover mark = symbolView(12, 6);
                final TextView name = line("", 17, INK, true), detail = line("", 12, MUTED, false);
                final TextView check = line("✓", 15, BG, true);
                List<Swaps.Card> cards;

                SetTile() {
                    super(a);
                    setGravity(Gravity.CENTER_VERTICAL);
                    setPadding(dp(10), 0, dp(12), 0);
                    addView(mark, dp(56), dp(56));
                    space(this, 12, 0);
                    LinearLayout labels = box(false);
                    grow(this, labels, 1);
                    labels.addView(name, -1, dp(24));
                    labels.addView(detail, -1, dp(20));
                    check.setGravity(Gravity.CENTER);
                    check.setBackground(shape(MINT, 11));
                    addView(check, dp(22), dp(22));
                }
                void bind(List<Swaps.Card> set) {
                    if (cards != set) {
                        cards = set;
                        mark.load("@" + set.get(0).icon);
                        name.setText(set.get(0).playlist);
                    }
                    update();
                }
                void update() {
                    Swaps.Card front = cards.get(0);
                    boolean selected = whole ? front == from : front.playlist.equals(setName);
                    int used = whole ? swaps.activeCards(front.playlist) : 0;
                    GradientDrawable panel = shape(selected ? 0xff163d42 : PANEL, 14);
                    panel.setStroke(dp(selected ? 2 : 1), selected ? MINT : EDGE);
                    setBackground(panel);
                    check.setVisibility(selected ? VISIBLE : GONE);
                    name.setTextColor(selected ? MINT : INK);
                    String series = "Playlist".equals(front.category) ? "Season " + front.season : front.category;
                    if ("Promo".equals(series)) series = "Special";
                    String info = series + "  ·  " + cards.size() + " cards";
                    if (used > 0) info = used + " of " + cards.size() + " in use";
                    detail.setText(info);
                    detail.setTextColor(used > 0 ? GOLD : MUTED);
                    setContentDescription(front.playlist + ", " + info + (selected ? ", selected" : ""));
                }
            }
        }

        void enlarge(Swaps.Card card) {
            LinearLayout root = box(true);
            Dialog zoom = sheet(root);
            FrameLayout frame = new FrameLayout(a);
            Cover art = new Cover(a);
            art.setBackgroundColor(BG);
            art.setScaleType(ImageView.ScaleType.FIT_CENTER);
            art.bind(card);
            art.setContentDescription(card.title + " artwork by " + card.illustrator);
            art.setOnClickListener(v -> zoom.dismiss());
            frame.addView(art, -1, -1);
            TextView back = button("Back", v -> zoom.dismiss());
            back.setTextColor(MINT);
            overlay(frame, back, Gravity.TOP | Gravity.RIGHT, -2, dp(44), 0);
            root.addView(frame, -1, -1);
            zoom.show();
        }

        View cardFace(Swaps.Card card, boolean compact, boolean large, boolean zoomable) {
            FrameLayout display = new FrameLayout(a);
            display.setBackgroundColor(PANEL);
            if (Build.VERSION.SDK_INT >= 31) {
                Cover glow = new Cover(a);
                glow.bind(card);
                glow.setAlpha(.26f);
                glow.setRenderEffect(RenderEffect.createBlurEffect(dp(28), dp(28), Shader.TileMode.CLAMP));
                display.addView(glow, -1, -1);
            }

            int border = dp(compact ? 3 : 4), top = dp(compact ? 34 : large ? 52 : 42);
            int bottom = dp(compact ? 48 : large ? 72 : 59);
            // Measure against the dialog's actual bounds. Keep the cover square
            // and leave room for the corners after rotating the whole card.
            LinearLayout face = new LinearLayout(a) {
                protected void onMeasure(int w, int h) {
                    int width = Math.min(dp(350), Math.min(MeasureSpec.getSize(w) - dp(32),
                            MeasureSpec.getSize(h) - top - bottom + border - dp(38)));
                    width = Math.max(0, width);
                    super.onMeasure(MeasureSpec.makeMeasureSpec(width, MeasureSpec.EXACTLY),
                            MeasureSpec.makeMeasureSpec(width - border + top + bottom, MeasureSpec.EXACTLY));
                }
            };
            face.setOrientation(LinearLayout.VERTICAL);
            face.setPadding(border, 0, border, border);
            cardFrame(face, card, 15);
            face.setRotation(-3);
            face.setElevation(dp(9));
            face.setContentDescription(describe(card) + ", number " + card.number
                    + (zoomable ? ", enlarge artwork" : ""));
            if (zoomable) face.setOnClickListener(v -> enlarge(card));
            face.setFocusable(zoomable);
            overlay(display, face, Gravity.CENTER, -2, -2, 0);

            LinearLayout strip = box(true);
            int inset = dp(compact ? 5 : 9), icon = dp(large ? 26 : 21);
            strip.setPadding(inset, 0, inset, 0);
            strip.addView(new PreviewIcon(a, instrument(card), BG), icon, icon);
            space(strip, 5, 0);
            grow(strip, line(card.type, compact ? 14 : large ? 19 : 16, BG, true), 1);
            strip.addView(line("Power " + card.power, compact ? 12 : large ? 16 : 13, BG, true));
            space(strip, 6, 0);
            strip.addView(new PreviewIcon(a, card.power, BG), icon, icon);
            face.addView(strip, -1, top);
            Cover art = new Cover(a);
            art.bind(card);
            grow(face, art, 1);

            LinearLayout band = box(true), set = box(false);
            GradientDrawable black = shape(0xff000000, 0);
            float radius = dp(11);
            black.setCornerRadii(new float[]{0, 0, 0, 0, radius, radius, radius, radius});
            band.setBackground(black);
            band.setPadding(dp(4), 0, dp(8), 0);
            int logo = bottom - dp(9);
            band.addView(symbol(card), logo, logo);
            space(band, 4, 0);
            grow(band, set, 1);
            set.addView(line(card.playlist, compact ? 13 : large ? 20 : 16, INK, true));
            set.addView(line(card.position(swaps.sets.get(card.playlist).size()), large ? 15 : 12, MUTED, false));
            TextView code = label(compact ? card.id.replace(' ', '\n') : card.id, large ? 14 : 11, MUTED, false);
            code.setGravity(Gravity.RIGHT | Gravity.CENTER_VERTICAL);
            band.addView(code);
            face.addView(band, -1, bottom);
            return display;
        }

        void fact(LinearLayout body, String icon, String name, String value, int color, int size) {
            if (value.isEmpty()) return;
            View divider = new View(a);
            divider.setBackgroundColor(0xff30364c);
            body.addView(divider, -1, dp(1));
            LinearLayout row = box(true);
            row.setMinimumHeight(dp(size * 2));
            row.setPadding(0, dp(4), 0, dp(4));
            row.addView(new PreviewIcon(a, icon, color), dp(size + 3), dp(size + 3));
            space(row, 9, 0);
            row.addView(line(name, size, MUTED, false));
            space(row, 10, 0);
            TextView text = label(value, size, color == MUTED ? INK : color, true);
            text.setIncludeFontPadding(false);
            text.setGravity(Gravity.CENTER_VERTICAL | Gravity.RIGHT);
            row.addView(text, new LinearLayout.LayoutParams(0, -2, 1));
            body.addView(row, new LinearLayout.LayoutParams(-1, -2, 1));
        }

        // Separate from Choose card. A saved swap never changes which print is written.
        final class BoardPanel implements BoardWriter.Screen {
            static final int LILAC = 0xffd0b4ff, BLUE = 0xff8acaff;
            final Swaps.Card card;
            final Dialog page;
            Dialog help;
            final BoardWriter boardWriter;
            BoardWriter.Step phase = BoardWriter.Step.SCAN;
            String note = "Checking the board connection and reader.";
            String lastReport = "";
            int old, emptyScans, slotWidth;
            LinearLayout actions, playback;
            boolean wideCard;

            BoardPanel(Swaps.Card card) {
                this.card = card;
                boardWriter = new BoardWriter(card.cti, this);
                FrameLayout root = new FrameLayout(a);
                page = sheet(root, new Dialog(a, android.R.style.Theme_Material_NoActionBar_Fullscreen) {
                    @Override public void dismiss() {
                        // Android can deliver OnDismissListener after a queued write.
                        stopBoardSession();
                        super.dismiss();
                    }
                    @Override protected void onStart() {
                        super.onStart();
                        shared.put(Firmware.OVERLAY, (byte) 2);
                    }
                    @Override protected void onStop() {
                        stopBoardSession();
                        // The parent can already be gone during activity teardown.
                        if (shared.get(Firmware.OVERLAY) == 2)
                            shared.put(Firmware.OVERLAY, (byte) 1);
                        super.onStop();
                    }
                });
                root.setPadding(0, 0, 0, 0);
                root.addView(new Fitted() {
                    @Override View build(int w, int h) {
                        boolean portrait = w < dp(500) || h > w;
                        boolean small = w < dp(620) || h < dp(360);
                        LinearLayout panes = box(!portrait);
                        LinearLayout selected = box(false);
                        selected.setBackgroundColor(PANEL);
                        TextView name = line("Source   ·   Print " + card.cti, 14, MINT, true);
                        name.setGravity(Gravity.CENTER);
                        selected.addView(name, -1, dp(32));
                        grow(selected, cardFace(card, small, w >= dp(760) && h >= dp(480), false), 1);
                        TextView title = label(card.title + "   ·   " + card.performer, 15, INK, true);
                        title.setGravity(Gravity.CENTER);
                        title.setPadding(dp(12), dp(4), dp(12), dp(10));
                        title.setMaxLines(2);
                        title.setEllipsize(TextUtils.TruncateAt.END);
                        selected.addView(title, -1, -2);
                        grow(panes, selected, portrait ? 34 : 40);
                        LinearLayout body = box(false), header = box(true);
                        ScrollView scroll = new ScrollView(a);
                        actions = box(false);
                        int inset = dp(small ? 14 : 22);
                        int panelWidth = portrait ? w : Math.round(w * .6f);
                        wideCard = panelWidth - 2 * inset >= dp(510);
                        slotWidth = Math.min(dp(62), (panelWidth - 2 * inset - dp(72)) / 5);
                        header.setPadding(inset, dp(6), inset, dp(6));
                        boolean narrow = panelWidth < dp(370);
                        grow(header, line("Clone Card", narrow ? 17 : 21, INK, true), 1);
                        TextView tags = button("Supported tags", v -> supportedTags());
                        tags.setTextColor(LILAC);
                        tags.setPadding(dp(9), 0, dp(9), 0);
                        size(tags, 13);
                        header.addView(tags, -2, dp(44));
                        space(header, 8, 0);
                        header.addView(button("Exit", v -> close()), -2, dp(44));
                        body.addView(header, -1, -2);
                        actions.setPadding(inset, dp(10), inset, inset);
                        scroll.addView(actions, -1, -2);
                        grow(body, scroll, 1);
                        grow(panes, body, portrait ? 66 : 60);
                        render();
                        return panes;
                    }
                }, -1, -1);
                page.setOnCancelListener(d -> stopBoardSession());
                page.setOnDismissListener(d -> {
                    boardWriter.trace("Clone Card closed phase=" + phase);
                    stopBoardSession();
                    if (phase == BoardWriter.Step.WRITE || phase == BoardWriter.Step.VERIFY)
                        Toast.makeText(a, "Verification was not confirmed. Check the card before reuse.", Toast.LENGTH_LONG).show();
                    if (boardPanel == this) {
                        boardPanel = null;
                        if (extended && !playbackResult()) schedulePlayback();
                        else if (resetMode || panelExit != null) main.postDelayed(checkPlayback, 1100);
                    }
                });
            }

            void stopBoardSession() {
                if (help != null) help.dismiss();
                boardWriter.close();
            }

            void close() {
                stopBoardSession();
                page.dismiss();
            }

            public void show(BoardWriter.Step next, String text, int previous) {
                if (boardPanel != this || !page.isShowing()) { stopBoardSession(); return; }
                // The writer reports only slot 3. Empty scans cannot locate a tag on another slot.
                emptyScans = next == BoardWriter.Step.INFO && boardWriter.scanState == 6
                        ? Math.min(3, emptyScans + 1) : 0;
                if (emptyScans == 3)
                    text = "Move your card to the middle slot (3). If it’s already there, lift it, clear the board and try again.";
                if (help != null && (next == BoardWriter.Step.ERROR || next == BoardWriter.Step.RETRY
                        || next == BoardWriter.Step.CONFIRM || next == BoardWriter.Step.DONE)) help.dismiss();
                // Deduplicate the UI locally. Never log this preview or its tag contents.
                String report = boardWriter.profile + "/" + boardWriter.scanState + "/" + boardWriter.pc
                        + "/" + boardWriter.modelCode + "/" + boardWriter.epcHex;
                if (next == phase && text.equals(note) && old == previous && report.equals(lastReport)) return;
                lastReport = report;
                boardWriter.trace("Clone Card phase=" + next + " scan=" + boardWriter.scanState
                        + " family=" + boardWriter.profile + " emptyScans=" + emptyScans);
                phase = next;
                note = text;
                old = previous;
                if (extended && playbackResult()) schedulePlayback();
                if (actions == null) return;
                render();
                ((ScrollView)actions.getParent()).scrollTo(0, 0);
            }

            void notice(LinearLayout parent, String icon, int color, String title, String description) {
                LinearLayout row = box(true), copy = box(false);
                if (icon == null) {
                    ProgressBar spinner = new ProgressBar(a);
                    spinner.setIndeterminateTintList(ColorStateList.valueOf(color));
                    row.addView(spinner, dp(24), dp(24));
                } else row.addView(new PreviewIcon(a, icon, color), dp(24), dp(24));
                space(row, 12, 0);
                copy.addView(label(title, 15, color, true));
                space(copy, 0, 3);
                copy.addView(label(description, 14, INK, false));
                row.addView(copy, new LinearLayout.LayoutParams(0, -2, 1));
                parent.addView(row, -1, -2);
            }

            boolean playbackResult() {
                return phase == BoardWriter.Step.DONE && boardWriter.profile == 1;
            }

            void showPlayback() {
                if (playback == null) return;
                playback.removeAllViews();
                boolean active = extended && modeConfirmed && modeLink != null && modeLink == Firmware.unityGatt();
                boolean failed = extended && !modeConfirmed && modeLink != null && modeClient == null;
                int color = active ? MINT : failed ? GOLD : LILAC;
                GradientDrawable background = shape(active ? 0xff12383c : failed ? 0xff392c22 : 0xff28233e, 14);
                background.setStroke(dp(1), active ? 0xff29897e : failed ? 0xff926431 : 0xff584782);
                playback.setBackground(background);
                if (active) {
                    notice(playback, "Shield", MINT, "Extended Compatibility enabled",
                            "Your board is set to read originals and NFC-V tags.");
                } else if (extended && !failed) {
                    notice(playback, null, LILAC, modeClient != null ? "Enabling Extended Compatibility…"
                            : "Extended Compatibility saved", "Waiting for the board to confirm. Reconnect if needed.");
                } else {
                    notice(playback, "Chip", color, failed ? "Board didn’t confirm the change" : "NFC-V · Custom firmware required",
                            failed ? "Your choice is saved. Check the board connection and try again."
                                    : "Play this tag alongside original cards.");
                    space(playback, 0, 12);
                    TextView enable = button(failed ? "Try again" : "Enable Extended Compatibility", v -> {
                        if (boardPanel != this || !page.isShowing() || modeClient != null) return;
                        savePlayback(true);
                        showPlayback();
                    });
                    enable.setBackground(shape(color, 10));
                    enable.setTextColor(BG);
                    size(enable, 16);
                    enable.setMinHeight(dp(50));
                    playback.addView(enable, -1, -2);
                }
            }

            void supportedTags() {
                if (help != null) return;
                Dialog popup = new Dialog(a, android.R.style.Theme_Material_Dialog_NoActionBar);
                help = popup;
                LinearLayout body = box(false);
                body.setBackground(shape(PANEL, 16));
                body.setPadding(dp(18), dp(16), dp(18), dp(16));
                body.addView(label("Supported tags", 19, INK, true));
                body.addView(label("Writing requires custom board firmware.", 14, MUTED, false));
                space(body, 0, 14);
                notice(body, "Clone", MINT, "Mode 3 · ICODE ILT and ILT-M",
                        "Only the identifier is copied. Locked identifiers cannot be replaced. Stock playback is unverified.");
                space(body, 0, 14);
                notice(body, "Chip", LILAC, "NFC-V · ISO 15693",
                        "SLIX, SLIX2 or similar tags need four-byte blocks, readable lock status and a writable block 1. "
                        + "Experimental playback requires Extended Compatibility."
                        + (boardWriter.dual ? "" : " This board hasn’t confirmed NFC-V support."));
                space(body, 0, 14);
                body.addView(label("MIFARE Classic and NTAG21x are unsupported.", 13, MUTED, false));
                space(body, 0, 12);
                TextView done = button("Got it", v -> popup.dismiss());
                done.setBackground(shape(LILAC, 10));
                done.setTextColor(BG);
                body.addView(done, -1, dp(44));
                ScrollView scroll = new ScrollView(a);
                scroll.addView(body, -1, -2);
                popup.setContentView(scroll);
                popup.setOnDismissListener(d -> help = null);
                Window window = popup.getWindow();
                window.setBackgroundDrawable(new ColorDrawable(0));
                window.getDecorView().setSystemUiVisibility(page.getWindow().getDecorView().getSystemUiVisibility());
                popup.show();
                window.setLayout(Math.min(dp(360), page.getWindow().getDecorView().getWidth() - dp(24)), -2);
            }

            void placement(int tone, boolean occupied, Swaps.Card found) {
                FrameLayout tray = new FrameLayout(a);
                tray.setBackground(shape(PANEL, 16));
                tray.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
                LinearLayout board = box(true);
                board.setGravity(Gravity.CENTER);
                tray.addView(board, -1, -1);
                int height = slotWidth * 3 / 2;
                for (int i = 1; i <= 5; i++) {
                    if (i > 1) space(board, 8, 0);
                    String number = i != 3 ? Integer.toString(i) : occupied ? "" : tone == BoardWriter.SLOT_AMBER ? "!" : "3";
                    TextView slot = line(number,
                            i == 3 ? 22 : 15, i == 3 ? INK : MUTED, true);
                    slot.setGravity(Gravity.CENTER);
                    GradientDrawable edge = shape(BG, 7);
                    edge.setStroke(dp(1), i == 3 ? tone : EDGE);
                    slot.setBackground(edge);
                    board.addView(slot, slotWidth, height);
                }
                // The two light bars mirror the two LEDs addressed by BoardWriter.
                View glow = new View(a) {
                    final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
                    @Override protected void onDraw(Canvas c) {
                        c.translate(getWidth()/2f, getHeight()/2f);
                        float x = slotWidth / 2f, y = height / 2f;
                        paint.setColor(tone);
                        paint.setStyle(Paint.Style.FILL);
                        paint.clearShadowLayer();
                        paint.setAlpha(55);
                        c.drawRoundRect(-x, -y, x, y, dp(7), dp(7), paint);
                        paint.setAlpha(255);
                        paint.setShadowLayer(dp(10), 0, 0, tone);
                        paint.setStyle(Paint.Style.STROKE);
                        paint.setStrokeWidth(dp(2));
                        c.drawRoundRect(-x, -y, x, y, dp(7), dp(7), paint);
                        paint.setStrokeCap(Paint.Cap.ROUND);
                        paint.setStrokeWidth(dp(4));
                        paint.setShadowLayer(dp(7), 0, 0, tone);
                        y += dp(7);
                        c.drawLine(-x*.7f, -y, x*.7f, -y, paint);
                        c.drawLine(-x*.7f, y, x*.7f, y, paint);
                    }
                };
                if (Build.VERSION.SDK_INT < 28) glow.setLayerType(View.LAYER_TYPE_SOFTWARE, null);
                tray.addView(glow, new FrameLayout.LayoutParams(slotWidth + dp(48), -1, Gravity.CENTER));
                if (!occupied || phase == BoardWriter.Step.WRITE || phase == BoardWriter.Step.VERIFY) {
                    AlphaAnimation pulse = new AlphaAnimation(.48f, 1);
                    pulse.setDuration(850);
                    pulse.setRepeatMode(Animation.REVERSE);
                    pulse.setRepeatCount(Animation.INFINITE);
                    glow.startAnimation(pulse);
                }
                if (occupied) {
                    View tag;
                    if (found != null) {
                        Face face = new Face(dp(84), false);
                        face.bind(found);
                        float scale = (height - dp(6)) / (float)dp(148);
                        face.setScaleX(scale);
                        face.setScaleY(scale);
                        tray.addView(face, new FrameLayout.LayoutParams(dp(84), dp(148), Gravity.CENTER));
                        tag = face;
                    } else {
                        LinearLayout blank = box(false);
                        blank.setGravity(Gravity.CENTER);
                        blank.setBackground(shape(0xffe9f1ff, 5));
                        if (boardWriter.profile >= 2 && boardWriter.pc >= 0 && boardWriter.pc < 0x0800) {
                            TextView plus = label("+", 24, 0xff354563, true);
                            plus.setGravity(Gravity.CENTER);
                            blank.addView(plus, -1, -1);
                        } else blank.addView(new PreviewIcon(a, "Chip", 0xff354563), slotWidth/2, slotWidth/2);
                        tray.addView(blank, new FrameLayout.LayoutParams((height-dp(6))*4/7, height-dp(6), Gravity.CENTER));
                        tag = blank;
                    }
                    if (phase == BoardWriter.Step.READY) {
                        TranslateAnimation settle = new TranslateAnimation(0, 0, -dp(14), 0);
                        settle.setDuration(240);
                        tag.startAnimation(settle);
                    }
                }
                actions.addView(tray, -1, height + dp(40));
                space(actions, 0, 12);
            }

            void field(String name, String value, int color) {
                if (value.isEmpty()) return;
                LinearLayout row = box(true);
                row.setPadding(0, dp(4), 0, dp(4));
                row.addView(label(name, 14, MUTED, false), dp(106), -2);
                row.addView(label(value, 14, color, true), new LinearLayout.LayoutParams(0, -2, 1));
                actions.addView(row, -1, -2);
            }

            void cardFact(LinearLayout parent, String icon, String name, String value) {
                if (value.isEmpty()) return;
                if (wideCard) {
                    if (parent.getChildCount() > 0) space(parent, 0, 9);
                    parent.addView(label(name, 12, MUTED, false));
                    parent.addView(label(value, 14, INK, true));
                } else fact(parent, icon, name, value, MUTED, 13);
            }

            void physicalCard(Swaps.Card found, boolean finished) {
                int number = finished ? card.cti : old;
                LinearLayout panel = box(wideCard), row = box(true), details = box(false);
                panel.setPadding(dp(12), dp(12), dp(12), dp(12));
                panel.setBackground(shape(PANEL, 12));
                panel.addView(row, new LinearLayout.LayoutParams(wideCard ? 0 : -1, -2, wideCard ? 1 : 0));
                if (found != null) {
                    Face face = new Face(dp(84), false);
                    face.bind(found);
                    row.addView(face, dp(84), dp(148));
                    space(row, 14, 0);
                }
                row.addView(details, new LinearLayout.LayoutParams(0, -2, 1));
                details.addView(label((finished ? "Verified" : "Target   ·   Slot 3") +
                        (number == 0 ? "" : "   ·   Print " + number), 13, MINT, true));
                space(details, 0, 4);
                if (found == null) {
                    int bytes = (boardWriter.pc >> 11) * 2;
                    boolean nfcV = boardWriter.profile == 1;
                    boolean data = !boardWriter.epcHex.isEmpty() && !boardWriter.epcHex.matches("[0 ]+");
                    String title = number != 0 ? "Unknown print number" : nfcV ? "No DropMix print found"
                            : bytes == 0 ? "Empty identifier" : data ? "Unrecognized data" : "No matching DropMix card";
                    details.addView(label(title, 17, data ? GOLD : INK, true));
                    space(details, 0, 6);
                    if (nfcV) {
                        details.addView(label("Block 1 may contain other data.", 14, MUTED, false));
                    } else if (bytes == 0) {
                        details.addView(label("No ID is set. Other memory may contain data.", 14, MUTED, false));
                    } else if (boardWriter.epcHex.isEmpty()) {
                        details.addView(label("The board reported " + bytes + " identifier bytes without a preview.", 14, MUTED, false));
                    } else {
                        String size = bytes > 4 ? "First 4 of " + bytes + " identifier bytes" : "Identifier · " + bytes + " bytes";
                        details.addView(label(size, 13, MUTED, false));
                        if (!boardWriter.epcText.isEmpty())
                            details.addView(label("Text   “" + boardWriter.epcText + "”" + (bytes > 4 ? "…" : ""), 17, INK, true));
                        TextView hex = label("Hex    " + boardWriter.epcHex, 15, INK, false);
                        hex.setTypeface(Typeface.MONOSPACE);
                        details.addView(hex);
                    }
                    if (phase == BoardWriter.Step.READY && (nfcV || bytes > 0))
                        details.addView(label(nfcV ? "Writing replaces all four bytes in block 1."
                                : "Writing replaces the current identifier.", 14, GOLD, true));
                } else {
                    details.addView(label(found.title, 19, INK, true));
                    details.addView(label(found.performer, 15, INK, false));
                    space(details, 0, 6);
                    details.addView(label(found.type + "   ·   Power " + found.power, 14, tint(found), true));
                    details.addView(label(found.playlist + " #" + found.number + "   ·   " + found.id, 13, MUTED, false));
                    space(details, 0, 4);
                    details.addView(label(found.key + "   ·   " + found.tempo + " BPM   ·   " + found.bars + " bars", 13, INK, false));
                    details.addView(label(found.genre + (found.year.isEmpty() ? "" : "   ·   " + found.year), 13, MUTED, false));
                    LinearLayout extra = box(false);
                    if (wideCard) space(panel, 12, 0);
                    else space(panel, 0, 10);
                    cardFact(extra, "Wild".equals(found.type) ? "Wild" : found.instruments, "Instruments", found.instruments);
                    cardFact(extra, "Series", "Series", found.series());
                    cardFact(extra, "Illustrator", "Illustrator", found.illustrator);
                    panel.addView(extra, wideCard ? dp(168) : -1, -2);
                }
                actions.addView(panel, -1, -2);
                space(actions, 0, 12);
            }

            void render() {
                actions.removeAllViews();
                boolean ask = phase == BoardWriter.Step.CONFIRM;
                boolean start = phase == BoardWriter.Step.READY;
                boolean retry = phase == BoardWriter.Step.RETRY;
                boolean error = phase == BoardWriter.Step.ERROR;
                boolean success = phase == BoardWriter.Step.DONE;
                boolean info = phase == BoardWriter.Step.INFO;
                int kind = boardWriter.profile, state = boardWriter.scanState;
                boolean scanning = phase == BoardWriter.Step.SCAN;
                boolean placing = scanning || emptyScans > 0 || (info && (state == 7 || state == 14));
                boolean busy = phase == BoardWriter.Step.CHECK || phase == BoardWriter.Step.WRITE
                        || phase == BoardWriter.Step.VERIFY;
                Swaps.Card found = success ? card : swaps.cards.get(old);
                int color = error || retry ? 0xffff9393 : ask || busy || (info && (kind != 0 || state == 7 || state == 14 || state == 16)) ? GOLD
                        : placing ? BLUE : MINT;
                String heading = error ? "Session stopped" : retry ? "Check the tag" : success ? "Data verified"
                        : info && (state == 7 || state == 14) ? "Check the middle slot"
                        : emptyScans == 3 ? "No card read in slot 3" : placing ? "Place one card in the middle"
                        : info && state == 12 ? "Tag locked" : info && state == 13 ? "Unsupported chip"
                        : ask ? "Overwrite this tag?" : phase == BoardWriter.Step.WAIT ? "Waiting for board"
                        : phase == BoardWriter.Step.WRITE ? "Writing" : phase == BoardWriter.Step.VERIFY ? "Verifying"
                        : phase == BoardWriter.Step.CHECK ? "Checking the tag"
                        : info && state == 16 ? "Tag detected"
                        : start && old == card.cti ? "This print is already on the tag"
                        : found != null ? "Card identified" : kind != 0 ? "Tag detected"
                        : "Waiting for a card";
                LinearLayout top = box(true);
                if (success || busy) {
                    if (success) top.addView(new PreviewIcon(a, "Checked", MINT), dp(26), dp(26));
                    else {
                        ProgressBar spinner = new ProgressBar(a);
                        spinner.setIndeterminateTintList(ColorStateList.valueOf(color));
                        top.addView(spinner, dp(22), dp(22));
                    }
                    space(top, 8, 0);
                }
                TextView status = label(heading, 20, color, true);
                status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
                top.addView(status, new LinearLayout.LayoutParams(0, -2, 1));
                actions.addView(top, -1, -2);
                space(actions, 0, 10);
                boolean occupied = start || ask || busy || (info && (state == 12 || state == 13 || state == 16));
                if (placing || occupied) {
                    int tone = start || ask ? BoardWriter.SLOT_MINT
                            : scanning || emptyScans > 0 ? BoardWriter.SLOT_BLUE : BoardWriter.SLOT_AMBER;
                    placement(tone, occupied, found);
                }
                boolean details = kind != 0 && !placing && !error && !retry && !busy;
                if (details && !success) physicalCard(found, false);
                if ((start || ask || success) && !playbackResult() && (kind == 1 || kind == 3 || kind == 4)) {
                    boolean nfcV = kind == 1;
                    notice(actions, nfcV ? "Chip" : "Clone", nfcV ? LILAC : MINT,
                            nfcV ? "NFC-V · Custom firmware required" : "Mode 3 · Native card format",
                            nfcV ? "Use Extended Compatibility for NFC-V. Maximum Performance reads Mode 3 only."
                                    : "Only the card ID is copied. Playback on stock firmware is unverified.");
                    space(actions, 0, 10);
                }
                actions.addView(label(note, 15, ask ? GOLD : INK, false));
                if (playbackResult()) {
                    space(actions, 0, 12);
                    playback = box(false);
                    playback.setPadding(dp(14), dp(14), dp(14), dp(14));
                    playback.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
                    actions.addView(playback, -1, -2);
                    showPlayback();
                }
                if (start || ask || retry) {
                    space(actions, 0, 14);
                    TextView go = button(retry ? "Scan again" : ask ? "Confirm overwrite" : "Review write", v -> {
                        if (boardPanel != this || !page.isShowing()) return;
                        if (retry && phase == BoardWriter.Step.RETRY) boardWriter.retry();
                        else if (ask && phase == BoardWriter.Step.CONFIRM) boardWriter.confirmOverwrite();
                        else if (start && phase == BoardWriter.Step.READY) {
                            boardWriter.trace("Review write");
                            boardWriter.review();
                        }
                    });
                    go.setTextColor(BG);
                    go.setBackground(shape(color, 10));
                    actions.addView(go, -1, dp(48));
                }
                if (details) {
                    space(actions, 0, 16);
                    if (success) physicalCard(found, true);
                    actions.addView(label("Tag details", 16, MINT, true));
                    field("Tag type", boardWriter.tagType(kind), INK);
                    field("Model code", boardWriter.modelCode, INK);
                    if (boardWriter.pc >= 0 && !success) {
                        field("Header", String.format(java.util.Locale.ROOT, "PC %04X   ·   %d EPC bytes",
                                boardWriter.pc, (boardWriter.pc >> 11) * 2), INK);
                    }
                    if (kind >= 3) field("Write area", "Identifier only · 12 bytes", INK);
                    if (kind == 1) {
                        field("Write area", "Block 1 · 4 bytes", INK);
                        field("Lock status", state == 12 ? "Locked or protected"
                                : state == 2 ? "No lock reported" : "Unknown", INK);
                    } else field("Lock status", "Unknown · a scan cannot tell whether the tag is locked", INK);
                }
            }
        }

        void preview(Swaps.Card card, boolean picking) {
            hideKeyboard();
            FrameLayout root = new FrameLayout(a);
            Dialog sheet = sheet(root);
            root.setPadding(0, 0, 0, 0);
            root.addView(new Fitted() {
                @Override View build(int w, int h) {
                    return previewBody(card, picking, w, h, sheet::dismiss);
                }
            }, -1, -1);
            sheet.show();
        }
        View previewBody(Swaps.Card card, boolean picking, int width, int height, Runnable dismiss) {
            boolean stack = width < dp(500) || height > width;
            LinearLayout root = box(!stack), details = box(false);
            boolean compact = stack ? height < dp(760) || width < dp(450)
                    : height < dp(340) || width < dp(620);
            boolean large = stack ? height >= dp(960) && width >= dp(550)
                    : height >= dp(480) && width >= dp(760);
            int pad = dp(compact ? 12 : large ? 28 : 18);
            int size = compact ? 13 : large ? 18 : 15;
            int artShare = !stack ? 42 : height < dp(610) ? 55 : 48;
            grow(root, cardFace(card, compact, large, true), artShare);
            grow(root, details, 100 - artShare);
            details.setPadding(pad + dp(4), pad, pad, pad);
            ScrollView scroll = new ScrollView(a);
            LinearLayout body = box(false), heading = box(true), song = box(false);
            scroll.setFillViewport(true);
            scroll.addView(body, -1, -2);
            grow(details, scroll, 1);
            heading.setGravity(Gravity.TOP);
            TextView title = label(card.title, compact ? 23 : large ? 34 : 29, INK, true);
            title.setIncludeFontPadding(false);
            song.addView(title, -1, -2);
            space(song, 0, 3);
            song.addView(label(card.performer, size + 2, MUTED, false), -1, -2);
            heading.addView(song, new LinearLayout.LayoutParams(0, -2, 1));
            space(heading, 10, 0);
            TextView close = button("Close", v -> dismiss.run());
            close.setTextColor(MINT);
            heading.addView(close, -2, dp(44));
            body.addView(heading, -1, -2);
            space(body, 0, compact ? 7 : 11);
            boolean wild = "Wild".equals(card.type);
            fact(body, wild ? "Wild" : card.instruments, wild ? "Instruments" : "Instrument",
                    card.instruments, tint(card), size);
            fact(body, "Key", "Key", card.key, MUTED, size);
            fact(body, "Tempo", "Tempo & length", card.tempo + " BPM  ·  " + card.bars + " bars", MUTED, size);
            fact(body, "Genre", card.year.isEmpty() ? "Genre" : "Genre & year",
                    card.genre + (card.year.isEmpty() ? "" : "  ·  " + card.year), MUTED, size);
            fact(body, "Series", "Series", card.series(), MUTED, size);
            fact(body, "Illustrator", "Illustrator", card.illustrator, MUTED, size);
            space(details, 0, compact ? 7 : 12);
            LinearLayout options = box(true);
            details.addView(options, -1, dp(large ? 54 : 48));
            LinearLayout write = box(true);
            write.setGravity(Gravity.CENTER);
            GradientDrawable violet = new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,
                    new int[]{0xffb49aff, 0xffefb5ff});
            violet.setCornerRadius(dp(10));
            write.setBackground(violet);
            write.addView(new PreviewIcon(a, "Clone", BG), dp(size + 6), dp(size + 6));
            space(write, 6, 0);
            write.addView(line("Clone Card", size + 1, BG, true));
            write.setContentDescription("Clone Card");
            write.setFocusable(true);
            write.setOnClickListener(v -> {
                if (boardPanel != null || foreground != a) return;
                stopPlaybackCheck();
                boardPanel = new BoardPanel(card);
                boardPanel.boardWriter.trace("Tap Clone Card extended=" + extended + " confirmed=" + modeConfirmed);
                boardPanel.page.show();
                BluetoothGatt game = Firmware.unityGatt();
                panelExit = game == null ? null : new BoardWriter.Cleanup() {
                    @Override boolean current(android.bluetooth.BluetoothDevice device) {
                        return panelExit == this && Firmware.unityGatt() == game && device.equals(game.getDevice());
                    }
                };
                boardPanel.boardWriter.cleanup = panelExit;
                boardPanel.boardWriter.detect(a);
            });
            grow(options, write, 1);
            if (picking) {
                boolean chosen = card == first || card == second;
                TextView pick = button(chosen ? "Remove from pair" : "Choose card", v -> {
                    dismiss.run();
                    select(card);
                });
                pick.setTextColor(BG);
                pick.setBackground(shape(MINT, 10));
                size(pick, size + 1);
                pick.setPadding(dp(4), 0, dp(4), 0);
                space(options, 8, 0);
                grow(options, pick, 1.25f);
            }
            return root;
        }

        void showComparison(LinearLayout next) {
            hideConflicts();
            if (comparison != null) content.removeView(comparison);
            comparison = next;
            for (int i = 0; i < content.getChildCount(); i++)
                content.getChildAt(i).setVisibility(next == null ? View.VISIBLE : View.GONE);
            if (next != null) {
                hideKeyboard();
                grow(content, next, 1);
            }
            highlight(pickingCards ? choose : savedTab);
        }
        // Artwork always identifies the physical card. The highlighted
        // description previews the replacement in the opposite panel.
        View swapPanel(Swaps.Card printed, Swaps.Card plays, int width, int height, boolean inactive) {
            String change = printed.warning(plays);
            ComparisonSize fit = new ComparisonSize(width, height, !change.isEmpty(), density);
            LinearLayout panel = box(false), body = box(!fit.tall);
            panel.setPadding(dp(10), dp(10), dp(10), dp(10));
            panel.setBackground(shape(PANEL, 16));
            body.setGravity(Gravity.CENTER);
            grow(panel, body, 1);

            Face face = new Face(fit.width, false);
            face.bind(printed);
            face.setContentDescription("Printed " + describe(printed));
            face.setOnClickListener(v -> preview(printed, false));

            LinearLayout header = box(true);
            header.setGravity(Gravity.CENTER);
            int icon = dp(fit.large ? 36 : 26);
            header.addView(symbol(printed), icon, icon);
            space(header, 7, 0);
            LinearLayout id = box(fit.tall);
            id.addView(line("Printed", fit.large ? 16 : 12, MUTED, true));
            if (fit.tall) space(id, 8, 0);
            id.addView(line(printed.id, fit.large ? 19 : 14, INK, true));
            header.addView(id);
            header.setContentDescription("Preview " + describe(printed));
            header.setOnClickListener(v -> preview(printed, false));

            LinearLayout result = box(false);
            result.setGravity(Gravity.CENTER);
            result.setPadding(dp(6), 0, dp(6), 0);
            result.setBackground(shape(0xff163d42, 10));
            TextView state = line(inactive ? "When on" : "Plays as", fit.large ? 16 : 12, MINT, true);
            TextView title = line(plays.title, fit.large ? 23 : 15, INK, true);
            title.setMaxLines(2);
            TextView part = partLine(plays, plays.type + "  ·  Power " + plays.power,
                    fit.large ? 18 : width < dp(265) ? 12 : 13);
            for (TextView text : new TextView[]{state, title, part}) {
                text.setGravity(Gravity.CENTER);
                result.addView(text, -1, -2);
                if (text != part) space(result, 0, fit.large ? 5 : 2);
            }
            result.setContentDescription(state.getText() + " " + describe(plays));
            result.setOnClickListener(v -> preview(plays, false));

            if (fit.tall) {
                body.addView(header, -1, fit.header);
                body.addView(face, fit.width, fit.height);
                space(body, 0, 8);
                body.addView(result, -1, fit.result);
            } else {
                body.addView(face, fit.width, fit.height);
                space(body, 9, 0);
                LinearLayout details = box(false);
                details.addView(header, -1, fit.header);
                details.addView(result, -1, fit.result);
                grow(body, details, 1);
            }
            if (!change.isEmpty()) {
                space(panel, 0, 6);
                TextView note = line(change, fit.large ? 17 : width < dp(265) ? 11 : 13, GOLD, true);
                note.setGravity(Gravity.CENTER);
                note.setBackground(shape(0xff48331f, 8));
                note.setContentDescription("Change for " + printed.id + ": " + change);
                panel.addView(note, -1, fit.note - dp(6));
            }
            return panel;
        }

        // A third column for instructions only works when both actions fit.
        // On narrow windows give the instructions their own line.
        void actions(TextView back, TextView hint, TextView apply) {
            FrameLayout bar = new FrameLayout(a) {
                @Override protected void onMeasure(int w, int h) {
                    boolean narrow = MeasureSpec.getSize(w) < dp(480);
                    int pad = dp(narrow ? 6 : 14);
                    back.setPadding(pad, 0, pad, 0);
                    apply.setPadding(pad, 0, pad, 0);
                    LayoutParams p = (LayoutParams) hint.getLayoutParams();
                    p.leftMargin = p.rightMargin = narrow ? 0 : dp(136);
                    boolean separateHint = narrow && hint.length() > 0;
                    p.height = dp(separateHint ? 26 : 42);
                    super.onMeasure(w, MeasureSpec.makeMeasureSpec(dp(separateHint ? 68 : 42), MeasureSpec.EXACTLY));
                }
            };
            hint.setGravity(Gravity.CENTER);
            apply.setTextColor(apply.isEnabled() ? BG : MUTED);
            apply.setBackground(shape(apply.isEnabled() ? MINT : EDGE, 10));
            overlay(bar, back, Gravity.BOTTOM | Gravity.LEFT, -2, dp(42), 0);
            overlay(bar, apply, Gravity.BOTTOM | Gravity.RIGHT, -2, dp(42), 0);
            overlay(bar, hint, Gravity.TOP, -1, -2, 0);
            comparison.addView(bar, -1, -2);
        }

        void compare(Swaps.Card left, Swaps.Card right, boolean editing) {
            Swaps.Plan plan = swaps.pair(left.cti, right.cti);
            boolean inactive = swaps.plan(plan.id()) != null ? !swaps.enabled(plan.id())
                    : !swaps.conflicts(plan).isEmpty();
            showComparison(box(false));
            grow(comparison, new Fitted() {
                @Override View build(int w, int h) {
                    int width = Math.min(dp(1030), w), height = Math.min(dp(680), h);
                    boolean stack = w < dp(480);
                    int gap = dp(stack ? 26 : width >= dp(900) ? 68 : 38);
                    int panelWidth = stack ? width : (width - gap) / 2;
                    int panelHeight = stack ? (height - gap) / 2 : height;
                    FrameLayout stage = new FrameLayout(a);
                    LinearLayout panels = box(!stack);
                    overlay(stage, panels, Gravity.CENTER, width, height, 0);
                    grow(panels, swapPanel(left, right, panelWidth, panelHeight, inactive), 1);
                    FrameLayout middle = new FrameLayout(a);
                    View arrow = new PreviewIcon(a, "Swap", MINT);
                    if (stack) arrow.setRotation(90);
                    int side = Math.min(gap, dp(48));
                    overlay(middle, arrow, Gravity.CENTER, side, side, 0);
                    panels.addView(middle, stack ? -1 : gap, stack ? gap : -1);
                    grow(panels, swapPanel(right, left, panelWidth, panelHeight, inactive), 1);
                    return stage;
                }
            }, 1);
            space(comparison, 0, 8);
            swapActions(plan, editing, "Lift and replace both cards to apply.");
        }

        // ListView measures rows with an unspecified height. Supply enough
        // height for both entries when they no longer fit side by side.
        View pair(View left, View right, int color, int minWidth, int rowHeight) {
            Space empty = left == null || right == null ? new Space(a) : null;
            TextView arrow = label(empty == null ? "⇄" : "", 20, color, true);
            arrow.setGravity(Gravity.CENTER);
            LinearLayout row = new LinearLayout(a) {
                @Override protected void onMeasure(int w, int h) {
                    boolean stack = MeasureSpec.getSize(w) < dp(minWidth);
                    setOrientation(stack ? VERTICAL : HORIZONTAL);
                    // Reserve the opposite column in landscape, but never a blank row when stacked.
                    if (empty != null) {
                        empty.setVisibility(stack ? GONE : INVISIBLE);
                        arrow.setVisibility(stack ? GONE : INVISIBLE);
                    }
                    for (int i = 0; i < 3; i++) {
                        LayoutParams p = (LayoutParams) getChildAt(i).getLayoutParams();
                        int size = i == 1 ? dp(stack ? 24 : 34) : 0;
                        p.width = stack ? -1 : size;
                        p.height = stack ? size : empty == null ? -1 : -2;
                    }
                    arrow.setRotation(stack ? 90 : 0);
                    // A single card measures its own height so its badge can wrap.
                    int height = dp(stack ? 2 * rowHeight + 24 : rowHeight);
                    super.onMeasure(w, empty == null ? MeasureSpec.makeMeasureSpec(height, MeasureSpec.EXACTLY)
                            : MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
                }
            };
            if (empty != null) {
                row.setMinimumHeight(dp(rowHeight));
                row.setGravity(Gravity.CENTER_VERTICAL);
            }
            grow(row, left == null ? empty : left, 1);
            row.addView(arrow);
            grow(row, right == null ? empty : right, 1);
            return row;
        }
        View setSummary(List<Swaps.Card> cards) {
            LinearLayout header = box(true), text = box(false);
            header.setBackground(shape(PANEL, 10));
            header.setPadding(dp(7), 0, dp(6), 0);
            Swaps.Card firstCard = cards.get(0);
            header.addView(symbol(firstCard), dp(43), dp(43));
            space(header, 8, 0);
            grow(header, text, 1);
            int total = swaps.sets.get(firstCard.playlist).size();
            String detail = cards.size() < total ? cards.size() + " of " + total + " cards"
                    : firstCard.playlist.equals(firstCard.category) ? total + " cards" : firstCard.category;
            text.addView(line(firstCard.playlist + "  ·  " + detail, 14, INK, true), -1, dp(19));
            String[] types = {"Lead", "Loop", "Beat", "Bass", "Wild", "FX"};
            String[] names = {"yellow", "red", "blue", "green", "Wild", "FX"};
            for (int i = 0; i < types.length; i += 3) {
                SpannableStringBuilder counts = new SpannableStringBuilder();
                for (int j = i; j < i + 3; j++) {
                    int count = 0, color = INK;
                    for (Swaps.Card c : cards) if (types[j].equals(c.type)) { count++; color = tint(c); }
                    if (j != i) counts.append("    ");
                    int start = counts.length();
                    counts.append(count + " " + names[j]);
                    counts.setSpan(new ForegroundColorSpan(color),
                            start, counts.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                }
                TextView summary = line("", 11, MUTED, false);
                summary.setText(colorWild(counts));
                text.addView(summary, -1, dp(15));
            }
            return header;
        }
        View matchCard(Swaps.Card card, Swaps.Card partner) {
            if (card == null) return null;
            LinearLayout row = box(true), text = box(false);
            Cover art = new Cover(a);
            round(art, EDGE, 6);
            art.bind(card);
            row.addView(art, dp(40), dp(40));
            space(row, 8, 0);
            row.addView(text, new LinearLayout.LayoutParams(0, -2, 1));
            TextView title = line("#" + card.number + "  " + card.title, 13, INK, true);
            if (partner == null) {
                row.setPadding(0, dp(4), 0, dp(4));
                LinearLayout heading = new LinearLayout(a) {
                    @Override protected void onMeasure(int w, int h) {
                        setOrientation(MeasureSpec.getSize(w) < dp(160) ? VERTICAL : HORIZONTAL);
                        super.onMeasure(w, h);
                    }
                };
                heading.setGravity(Gravity.CENTER_VERTICAL);
                heading.setBaselineAligned(false);
                // Only the title may shrink when the label and song name don't fit.
                heading.addView(title, new LinearLayout.LayoutParams(-2, dp(19), 1));
                space(heading, 8, 0);
                TextView badge = line("Unpaired", 11, 0xffc4cbe1, true);
                badge.setBackground(shape(0xff262d44, 5));
                badge.setPadding(dp(7), 0, dp(7), 0);
                heading.addView(badge, -2, dp(18));
                text.addView(heading, -2, -2);
            } else text.addView(title, -1, dp(19));
            String caption = card.type + "  ·  Power " + card.power;
            SpannableStringBuilder fields = new SpannableStringBuilder(colorWild(caption));
            if (partner != null && !card.type.equals(partner.type))
                fields.setSpan(new UnderlineSpan(), 0, card.type.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            if (partner != null && card.powerWarning(partner))
                fields.setSpan(new UnderlineSpan(), caption.indexOf("Power"), caption.length(),
                        Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            TextView part = line("", 12, tint(card), true);
            part.setText(fields);
            text.addView(part, -1, dp(18));
            row.setContentDescription("Preview " + describe(card) + (partner == null ? ", unpaired" : ""));
            row.setOnClickListener(v -> preview(card, false));
            return row;
        }
        void compareSets(Swaps.Plan plan, boolean editing) {
            showComparison(box(false));
            if (editing) highlight(setTab);
            int n = plan.left.size();
            comparison.addView(pair(setSummary(plan.left), setSummary(plan.right), MINT, 468, 55), -1, -2);
            LinearLayout status = box(true);
            status.setMinimumHeight(dp(37));
            comparison.addView(status, -1, -2);
            ListView matches = new ListView(a);
            matches.setDivider(new ColorDrawable(EDGE));
            matches.setDividerHeight(1);
            grow(comparison, matches, 1);
            List<Swaps.PreviewRow> all = plan.preview(false), changed = plan.preview(true);
            int changedPairs = changed.size() - plan.skipped.size();
            String summary = changedPairs == 0 ? (plan.fxPowerChanges == 0
                    ? "All " + n + " pairs match color and power" : "All " + n + " colors match")
                    : plan.colorChanges + " color change" + (plan.colorChanges == 1 ? "" : "s")
                    + (plan.powerChanges == 0 ? "" : "   ·   " + plan.powerChanges + " power change"
                        + (plan.powerChanges == 1 ? "" : "s"));
            TextView counts = label(changedPairs == 0 ? summary : n + " pairs   ·   " + summary,
                    12, changedPairs == 0 ? MUTED : GOLD, true);
            status.addView(counts, new LinearLayout.LayoutParams(0, -2, 1));
            CheckBox differences = new CheckBox(a);
            differences.setText("Show differences");
            differences.setButtonTintList(ColorStateList.valueOf(MINT));
            differences.setTextColor(INK);
            size(differences, 12);
            if (changedPairs > 0) status.addView(differences);
            BaseAdapter adapter = new BaseAdapter() {
                List<Swaps.PreviewRow> rows() { return differences.isChecked() ? changed : all; }
                public int getCount() { return rows().size(); }
                public Swaps.PreviewRow getItem(int i) { return rows().get(i); }
                public long getItemId(int i) { return i; }
                public View getView(int i, View old, ViewGroup parent) {
                    Swaps.PreviewRow row = getItem(i);
                    return pair(matchCard(row.left, row.right), matchCard(row.right, row.left),
                            row.changed ? GOLD : MUTED, 354, 49);
                }
            };
            matches.setAdapter(adapter);
            differences.setOnCheckedChangeListener((v, checked) -> {
                counts.setText((checked ? changedPairs + " of " : "") + n + " pairs   ·   " + summary);
                adapter.notifyDataSetChanged();
                matches.setSelection(0);
            });
            space(comparison, 0, 6);
            swapActions(plan, editing, !plan.skipped.isEmpty() ? "" : plan.fxPowerChanges > 0
                    ? "FX use their new powers." : "Lift and replace cards after changes.");
        }

        String conflictCount(int count) {
            return count + (count == 1 ? " conflict" : " conflicts");
        }

        void swapActions(Swaps.Plan plan, boolean editing, String note) {
            boolean set = plan.isSet();
            Swaps.Plan existing = swaps.plan(plan.id());
            boolean duplicate = editing && existing != null;
            boolean enabled = swaps.enabled(plan.id());
            int conflicts = swaps.conflicts(plan).size();
            String action;
            if (duplicate) {
                note = "Already saved · " + (enabled ? "On" : "Off");
                action = "View saved";
            } else if (conflicts > 0) {
                note = conflictCount(conflicts) + (editing ? " · Will save as off" : " · Check Saved");
                action = editing ? "Save as off" : "Blocked";
            } else if (editing) {
                action = set ? "Swap all " + plan.left.size() + " pairs" : "Swap cards";
            } else {
                note = enabled ? (set ? "On · Sets play as swapped" : "On · Cards play as swapped")
                        : "Off · No active swap on these cards";
                action = (enabled ? "Turn off" : "Turn on") + (set ? " set swap" : "");
            }
            TextView back = button(editing ? (set ? "Change sets" : "Change cards") : "Back to saved", v -> goBack());
            TextView hint = label(note, 12, conflicts > 0 ? GOLD : MUTED, false);
            TextView apply = button(action, v -> {
                showComparison(null);
                if (editing) first = second = null;
                if (duplicate) {
                    manage();
                    if (set) compareSets(existing, false);
                    else compare(existing.left.get(0), existing.right.get(0), false);
                    return;
                }
                if (editing) {
                    if (set) setPicker.close();
                    swaps.add(plan);
                } else if (!swaps.setEnabled(plan.id(), !enabled)) {
                    manage();
                    return;
                }
                save();
            });
            if (!set) apply.setMinWidth(dp(122));
            apply.setEnabled(editing || conflicts == 0);
            actions(back, hint, apply);
        }

        void save() {
            hideConflicts();
            String changed = swaps.save();
            if (prefs.edit().putString("pairs", changed).commit()) {
                saved = changed;
                AppLog.info("Swaps saved count=" + swaps.count());
                swaps.publish(shared);
                updateHandle();
            } else {
                AppLog.info("ERROR saving swaps");
                swaps.restore(saved);
                prefs.edit().putString("pairs", saved).apply();
                Toast.makeText(a, "Could not save swaps. Check device storage.", Toast.LENGTH_LONG).show();
            }
            if (pairs == null || swaps.count() == 0) manage();
            else {
                savedTab.setText("Saved (" + swaps.count() + ")");
                pairs.adapter.refresh();
            }
        }

        final class SavedAdapter extends BaseAdapter {
            List<Long> ids = swaps.savedIds();

            void refresh() {
                ids = swaps.savedIds();
                notifyDataSetChanged();
            }
            public int getCount() { return ids.size(); }
            public Swaps.Plan getItem(int pos) { return swaps.plan(ids.get(pos)); }
            public long getItemId(int pos) { return ids.get(pos); }
            public boolean hasStableIds() { return true; }
            public int getViewTypeCount() { return 2; }
            public int getItemViewType(int pos) { return getItem(pos).isSet() ? 1 : 0; }
            public View getView(int pos, View old, ViewGroup parent) {
                Swaps.Plan plan = getItem(pos);
                SavedSize fit = ((SavedGrid) parent).fit;
                SavedTile tile = (SavedTile) old;
                if (tile == null || tile.fit != fit) tile = new SavedTile(fit, plan.isSet());
                tile.bind(plan);
                return tile;
            }
        }

        final class SavedGrid extends GridView {
            final SavedAdapter adapter = new SavedAdapter();
            SavedSize fit;
            int width, height;

            SavedGrid() {
                super(a);
                setSelector(new ColorDrawable(0));
                setStretchMode(STRETCH_COLUMN_WIDTH);
                setVerticalScrollBarEnabled(true);
                setAdapter(adapter);
                setOnScrollListener(new OnScrollListener() {
                    public void onScrollStateChanged(AbsListView view, int state) {
                        if (state != SCROLL_STATE_IDLE) hideConflicts();
                    }
                    public void onScroll(AbsListView view, int start, int visible, int total) {}
                });
            }

            @Override protected void onMeasure(int w, int h) {
                int x = MeasureSpec.getSize(w), y = MeasureSpec.getSize(h);
                if (fit == null || width != x || height != y) {
                    width = x;
                    height = y;
                    fit = new SavedSize(x, y, density);
                    setNumColumns(fit.columns);
                    setHorizontalSpacing(fit.gap);
                    setVerticalSpacing(fit.gap);
                }
                super.onMeasure(w, h);
            }
        }

        void hideConflicts() {
            if (conflictDetails == null) return;
            pages.removeView(conflictDetails);
            conflictButton.setText(conflictButton.getText().toString().replace('▴', '▾'));
            conflictDetails = null;
            conflictButton = null;
        }

        // Keep the grid's fixed tile sizes and scroll position while details are open.
        void showConflicts(SavedTile tile) {
            TextView anchor = tile.conflicts;
            boolean collapse = conflictButton == anchor;
            hideConflicts();
            if (collapse) return;
            Set<Swaps.Plan> conflicts = swaps.conflicts(tile.plan);
            if (conflicts.isEmpty()) return;
            LinearLayout body = box(false);
            body.setPadding(dp(12), dp(9), dp(12), dp(9));
            TextView title = label("Turn off " + (conflicts.size() == 1 ? "this swap" : "these swaps") + " first",
                    12, GOLD, true);
            title.setGravity(Gravity.CENTER);
            body.addView(title, -1, dp(20));
            for (Swaps.Plan other : conflicts) {
                Swaps.Card left = other.left.get(0), right = other.right.get(0);
                String name = other.isSet() ? left.playlist + " ⇄ " + right.playlist
                        : left.title + " ⇄ " + right.title;
                TextView row = label(name, 13, INK, true);
                row.setGravity(Gravity.CENTER);
                row.setPadding(0, dp(3), 0, dp(3));
                body.addView(row, -1, -2);
                if (!other.isSet()) {
                    TextView ids = label(left.id + " ⇄ " + right.id, 11, MUTED, false);
                    ids.setGravity(Gravity.CENTER);
                    body.addView(ids, -1, -2);
                }
            }
            // Open over the printed cards, leaving the tabs and controls accessible.
            android.graphics.Rect bounds = new android.graphics.Rect(), grid = new android.graphics.Rect();
            anchor.getDrawingRect(bounds);
            pages.offsetDescendantRectToMyCoords(anchor, bounds);
            pairs.getDrawingRect(grid);
            pages.offsetDescendantRectToMyCoords(pairs, grid);
            SavedSize fit = tile.fit;
            int gap = dp(8), width = 2 * fit.width + fit.arrow;
            int above = bounds.top - gap - grid.top, below = grid.bottom - bounds.bottom - gap;
            boolean up = above >= dp(110) || above >= below;
            int room = fit.beside ? grid.height() : up ? above : below;
            conflictDetails = new ScrollView(a);
            GradientDrawable panel = shape(PANEL, 8);
            panel.setStroke(dp(1), EDGE);
            conflictDetails.setBackground(panel);
            conflictDetails.setElevation(dp(6));
            conflictDetails.setScrollbarFadingEnabled(false);
            conflictDetails.addView(body, -1, -2);
            conflictDetails.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(Math.min(room, fit.height), View.MeasureSpec.AT_MOST));
            FrameLayout.LayoutParams pos = new FrameLayout.LayoutParams(width, conflictDetails.getMeasuredHeight());
            android.graphics.Rect card = new android.graphics.Rect();
            tile.left.getDrawingRect(card);
            pages.offsetDescendantRectToMyCoords(tile.left, card);
            pos.leftMargin = card.left;
            pos.topMargin = fit.beside
                    ? Math.max(grid.top, Math.min(card.centerY() - pos.height / 2, grid.bottom - pos.height))
                    : up ? bounds.top - gap - pos.height : bounds.bottom + gap;
            pages.addView(conflictDetails, pos);
            conflictButton = anchor;
            anchor.setText(conflictCount(conflicts.size()) + " ▴");
        }

        final class SavedTile extends LinearLayout {
            final SavedSize fit;
            final boolean set;
            Swaps.Plan plan;
            final Face left, right;
            final Switch toggle = new Switch(a);
            final TextView conflicts = button("", v -> showConflicts(this));
            final PreviewIcon arrow = new PreviewIcon(a, "Swap", MINT);

            SavedTile(SavedSize fit, boolean set) {
                super(a);
                this.fit = fit;
                this.set = set;
                setLayoutParams(new AbsListView.LayoutParams(-1, fit.itemHeight));
                setBackground(shape(0xff171c30, 14));
                setOrientation(fit.beside ? HORIZONTAL : VERTICAL);
                setGravity(Gravity.CENTER);
                LinearLayout cards = box(true);
                left = savedFace();
                right = savedFace();
                cards.addView(left, fit.width, fit.height);
                cards.addView(arrow, fit.arrow, fit.arrow);
                cards.addView(right, fit.width, fit.height);
                addView(cards, -2, fit.height);
                space(this, fit.beside ? 16 : 0, fit.beside ? 0 : 4);

                LinearLayout controls = box(!fit.beside);
                controls.setGravity(Gravity.CENTER);
                toggle.setShowText(false);
                size(toggle, 13);
                toggle.setSwitchPadding(dp(6));
                controls.addView(toggle, -2, dp(48));
                conflicts.setPadding(dp(2), 0, dp(2), 0);
                conflicts.setTextColor(GOLD);
                size(conflicts, 12);
                if (fit.beside) {
                    controls.addView(conflicts, dp(82), dp(42));
                    space(controls, 0, 6);
                } else {
                    controls.addView(conflicts, new LinearLayout.LayoutParams(0, dp(42), 1));
                    space(controls, 6, 0);
                }
                TextView remove = button("Remove", v -> removeSaved(plan));
                if (fit.width < dp(110)) remove.setPadding(dp(7), 0, dp(7), 0);
                remove.setBackground(shape(EDGE, 10));
                controls.addView(remove, -2, dp(42));
                addView(controls, fit.beside ? -2 : 2 * fit.width + fit.arrow, fit.beside ? -2 : dp(48));
            }

            Face savedFace() {
                Face face = new Face(fit.width, false);
                if (set) {
                    face.setBackground(shape(MINT, 8));
                    face.mark.bind("Series");
                    face.art.setBackgroundColor(0xff000000);
                    face.art.setScaleType(ImageView.ScaleType.FIT_CENTER);
                    int pad = dp(5);
                    face.art.setPadding(pad, pad, pad, pad);
                    face.detail.setVisibility(GONE);
                    face.setOnClickListener(v -> compareSets(plan, false));
                } else face.setOnClickListener(v -> compare(plan.left.get(0), plan.right.get(0), false));
                return face;
            }

            void bind(Swaps.Plan savedPlan) {
                plan = savedPlan;
                Swaps.Card from = plan.left.get(0), to = plan.right.get(0);
                bindSide(left, from);
                bindSide(right, to);
                boolean on = swaps.enabled(plan.id());
                int blocked = swaps.conflicts(plan).size();
                conflicts.setVisibility(blocked > 0 ? VISIBLE : fit.beside ? GONE : INVISIBLE);
                conflicts.setText(conflictCount(blocked) + " ▾");
                conflicts.setContentDescription(conflictCount(blocked) + ", show or hide conflicting swaps");
                arrow.paint.setColor(on ? MINT : MUTED);
                arrow.invalidate();
                toggle.setOnCheckedChangeListener(null);
                toggle.setText(on ? "On" : "Off");
                toggle.setTextColor(on ? MINT : MUTED);
                if (Build.VERSION.SDK_INT >= 23) {
                    toggle.setThumbTintList(ColorStateList.valueOf(on ? MINT : MUTED));
                    toggle.setTrackTintList(ColorStateList.valueOf(on ? 0xff327572 : EDGE));
                }
                toggle.setChecked(on);
                toggle.setEnabled(blocked == 0);
                toggle.setAlpha(blocked == 0 ? 1 : .65f);
                toggle.setContentDescription((set ? "Swap sets " + from.playlist + " and " + to.playlist
                        : "Swap " + from.title + " and " + to.title) + (blocked > 0 ? ", " + conflictCount(blocked) : ""));
                toggle.setOnCheckedChangeListener((v, checked) -> {
                    if (swaps.setEnabled(plan.id(), checked)) save();
                    else bind(plan);
                });
            }

            void bindSide(Face face, Swaps.Card card) {
                if (set) {
                    int count = plan.left.size();
                    int skipped = swaps.sets.get(card.playlist).size() - count;
                    String info = skipped == 0 ? "Full set" : skipped + " skipped";
                    face.part.setText(count + " pairs");
                    face.art.load("@" + card.icon);
                    face.name.setText(card.playlist);
                    face.sub.setText(info);
                    face.sub.setTextColor(skipped == 0 ? MINT : GOLD);
                    face.setContentDescription("Compare " + card.playlist + ", " + count + " pairs, " + info);
                } else {
                    face.bind(card, card.id);
                    face.setContentDescription("Compare swap for " + describe(card));
                }
            }
        }

        void removeSaved(Swaps.Plan plan) {
            if (!plan.isSet()) {
                swaps.remove(plan.id());
                save();
                return;
            }
            new AlertDialog.Builder(a)
                    .setTitle("Remove " + plan.left.get(0).playlist + " ⇄ " + plan.right.get(0).playlist + "?")
                    .setMessage("This deletes all " + plan.left.size()
                            + " pairs. To keep them for later, switch the set off instead.")
                    .setNegativeButton("Cancel", null)
                    .setPositiveButton("Remove", (d, which) -> { swaps.remove(plan.id()); save(); }).show();
        }

        void manage() {
            tab(false);
            if (swaps.count() == 0) {
                TextView normal = label("All cards play as printed.", 18, INK, true);
                normal.setGravity(Gravity.CENTER);
                grow(content, normal, 1);
                content.addView(button("Choose cards", v -> picker()), -1, dp(44));
                return;
            }
            LinearLayout caption = box(true);
            caption.addView(label("A card can be in only one active swap at a time.\nLift and replace cards after changes.",
                    13, MUTED, false), new LinearLayout.LayoutParams(0, -2, 1));
            caption.setMinimumHeight(dp(48));
            TextView reset = button("Restore all", v -> new AlertDialog.Builder(a)
                    .setTitle("Remove all saved swaps?")
                    .setMessage("This removes all saved swaps, including those turned off. Your collection stays intact.")
                    .setNegativeButton("Cancel", null)
                    .setPositiveButton("Restore all", (d, which) -> { swaps.clear(); save(); }).show());
            reset.setTextColor(GOLD);
            caption.addView(reset);
            content.addView(caption, -1, -2);
            space(content, 0, 6);
            pairs = new SavedGrid();
            grow(content, pairs, 1);
        }
    }
}
