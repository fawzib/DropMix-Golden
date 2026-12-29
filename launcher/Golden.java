package com.hasbro.dropmix.preservation;

import android.app.*;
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
import android.util.Log;
import android.util.LruCache;
import android.view.*;
import android.view.inputmethod.*;
import android.widget.*;
import java.io.*;
import java.nio.*;
import java.nio.channels.FileChannel;
import java.util.*;
import java.util.concurrent.*;

/** Adds About, Swaps and Update to the home screen's top bar. */
public final class Golden extends Application implements Application.ActivityLifecycleCallbacks {
    private static final String TAG = "GoldenSwaps";
    private static final int BG = 0xff101323, PANEL = 0xff1e2338, EDGE = 0xff363d55, MUTED = 0xffb2bad3;
    static final int INK = 0xfffafaff, MINT = 0xff56e6d2, GOLD = 0xffffcf73;
    final Updater updates = new Updater(this);
    private Menu menu;
    private Activity foreground;
    private final String prefix = "bin/Data/sharedassets0.assets.split";
    private MappedByteBuffer shared;
    private Swaps swaps;
    private SharedPreferences prefs;
    private String saved;
    private final ExecutorService decoder = Executors.newSingleThreadExecutor();
    private final LruCache<String, Bitmap> covers = new LruCache<>(48);
    private final Handler main = new Handler(Looper.getMainLooper());

    @Override public void onCreate() {
        super.onCreate();
        registerActivityLifecycleCallbacks(this);
        prefs = getSharedPreferences("golden_swaps", MODE_PRIVATE);
        try (InputStream first = getAssets().open(prefix + 243);
             InputStream second = getAssets().open(prefix + 244);
             InputStream level = getAssets().open("bin/Data/level0.split4")) {
            swaps = new Swaps(first, second, level);
            try {
                swaps.restore(prefs.getString("pairs", ""));
            } catch (IllegalArgumentException invalid) {
                Log.w(TAG, "Ignoring invalid saved pairs", invalid);
                prefs.edit().remove("pairs").apply();
            }
            saved = swaps.save();
            // Preserve the collection across launches. Only the live header
            // and two swap banks are transient.
            File scanMap = new File(getNoBackupFilesDir(), "scan.map");
            try (RandomAccessFile file = new RandomAccessFile(scanMap, "rw")) {
                file.setLength(Swaps.SIZE);
                shared = file.getChannel().map(FileChannel.MapMode.READ_WRITE, 0, Swaps.SIZE);
                shared.order(ByteOrder.LITTLE_ENDIAN);
            }
            SaveBackup.initialize(shared, swaps);
            swaps.publish(shared);
            Os.setenv("GOLDEN_SCAN_MAP", scanMap.getAbsolutePath(), true);
            Log.i(TAG, "Loaded " + swaps.cards.size() + " cards, " + swaps.enabledCount()
                    + " enabled of " + swaps.count() + " saved swaps");
        } catch (Exception error) {
            Log.e(TAG, "Cannot initialize swaps", error);
            shared = null;
        }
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
            status = "Restored your mixes, collection and swaps.";
        } catch (IOException | RuntimeException failure) {
            apply(SaveBackup.load(previous(), swaps));
            status = "Restore failed. Your previous data was recovered.";
        }
        if (!file.delete()) throw new IOException("Could not finish restoring player data.");
        final String message = status;
        main.post(() -> Toast.makeText(this, message, Toast.LENGTH_LONG).show());
    }

    public void onActivityResumed(Activity a) {
        if (!a.getClass().getName().equals("com.harmonixmusic.dropmix.DropmixActivity")) return;
        foreground = a;
        a.getWindow().getDecorView().post(() -> {
            if (foreground != a || a.isFinishing() || a.isDestroyed() || shared == null) return;
            if (menu == null || menu.a != a) {
                menu = new Menu(a);
                menu.attach();
            }
            menu.header.removeCallbacks(menu.checkHeader);
            menu.watchHeader();
            updates.resume(a, shared, menu::refreshUpdate);
        });
    }
    public void onActivityCreated(Activity a, Bundle b) {}
    public void onActivityPaused(Activity a) {
        if (foreground == a) foreground = null;
        if (menu != null && menu.a == a) menu.hideHeader();
        updates.pause(a);
    }
    public void onActivityStarted(Activity a) {}
    public void onActivityStopped(Activity a) {}
    public void onActivitySaveInstanceState(Activity a, Bundle b) {}
    public void onActivityDestroyed(Activity a) {
        onActivityPaused(a);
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
            File files = getExternalFilesDir(null);
            if (files == null || !name.matches("[a-z0-9_]+")) throw new IOException("Card art unavailable");
            compressed.put(CardArt.thumbnail(new File(files, "CardAssets/card_art/" + name)));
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
                    Log.w(TAG, "Cannot read preview for " + name, error);
                }
            });
        }
    }

    // Small vector marks for the preview. Draw in a 24-unit square so the
    // same shapes work on the printed strip and in the information rows.
    private static final class PreviewIcon extends View {
        final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        final Path path = new Path();
        final int power;

        PreviewIcon(Activity a, String name, int color) {
            super(a);
            paint.setColor(color);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(1.8f);
            paint.setStrokeCap(Paint.Cap.ROUND);
            paint.setStrokeJoin(Paint.Join.ROUND);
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

    private final class Menu {
        final Activity a;
        final float density;
        Dialog dialog, prompt;
        FrameLayout header;
        HeaderIcon about, handle, update;
        final Runnable checkHeader = this::watchHeader;
        TextView choose, setTab, savedTab, commit;
        TextView message, later, install;
        ProgressBar progress;
        ListView pairs;
        GridView list;
        String setName;
        TextView setButton, step, expandSearch, pickerHint;
        LinearLayout comparison;
        boolean pickingCards;
        int tileHeight;
        LinearLayout content, slots;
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
        TextView label(String text, int size, int color, boolean bold) {
            TextView v = new TextView(a);
            v.setText(text);
            v.setTextColor(color);
            v.setTextSize(size);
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
            header.setVisibility(onHome() ? View.VISIBLE : View.GONE);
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
                prompt.setContentView(body);
                prompt.setOnCancelListener(d -> updates.cancel());
                Window w = prompt.getWindow();
                w.setBackgroundDrawable(new ColorDrawable(0));
                w.getDecorView().setSystemUiVisibility(a.getWindow().getDecorView().getSystemUiVisibility());
                prompt.show();
                w.setLayout(Math.min(dp(350), a.getWindow().getDecorView().getWidth() - dp(28)), -2);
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
            dialog = new Dialog(a, android.R.style.Theme_Material_NoActionBar_Fullscreen);
            LinearLayout root = box(false);
            root.setBackgroundColor(BG);
            root.setPadding(dp(16), dp(8), dp(16), dp(10));
            LinearLayout header = box(true);
            grow(header, label("Card swaps", 21, INK, true), 1);
            choose = button("Cards", v -> picker());
            setTab = button("Swap sets", v -> browseSets(true, null));
            savedTab = button("", v -> manage());
            header.addView(choose);
            space(header, 6, 0);
            header.addView(setTab);
            space(header, 6, 0);
            header.addView(savedTab);
            space(header, 16, 0);
            TextView close = button("Close", v -> dialog.dismiss());
            close.setTextColor(MINT);
            header.addView(close);
            root.addView(header, -1, dp(44));
            space(root, 0, 8);
            content = box(false);
            grow(root, content, 1);
            dialog.setContentView(root);
            dialog.setOnKeyListener((d, key, event) -> {
                if (key != KeyEvent.KEYCODE_BACK || comparison == null) return false;
                if (event.getAction() == KeyEvent.ACTION_UP) closeComparison();
                return true;
            });
            Window w = dialog.getWindow();
            w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN
                    | WindowManager.LayoutParams.SOFT_INPUT_ADJUST_PAN);
            w.getDecorView().setSystemUiVisibility(a.getWindow().getDecorView().getSystemUiVisibility());
            dialog.setOnDismissListener(d -> {
                dialog = null;
                query = null;
                slots = null;
                content = null;
                results = null;
                list = null;
                pairs = null;
                comparison = null;
                setButton = step = expandSearch = pickerHint = null;
                savedTab = choose = setTab = commit = null;
            });
            if (swaps.count() > 0) manage();
            else picker();
            dialog.show();
        }
        void tab(boolean picking) {
            hideKeyboard();
            pickingCards = picking;
            comparison = null;
            content.removeAllViews();
            pairs = null;
            savedTab.setText("Saved (" + swaps.count() + ")");
            highlight(picking ? choose : savedTab);
        }
        void highlight(TextView current) {
            for (TextView v : new TextView[]{choose, setTab, savedTab}) {
                boolean selected = v == current;
                v.setBackground(shape(selected ? 0xff163d42 : PANEL, 12));
                v.setTextColor(selected ? MINT : MUTED);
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
            v.setSingleLine(true);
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

        // The artwork, part and power stay together everywhere a card appears.
        final class Face extends FrameLayout {
            final Cover art = new Cover(a);
            final TextView badge = line("", 11, INK, true);
            Face() {
                super(a);
                round(this, PANEL, 8);
                addView(art, -1, -1);
                badge.setBackground(shape(0xeb101323, 5));
                badge.setPadding(dp(5), dp(2), dp(5), dp(2));
                overlay(this, badge, Gravity.BOTTOM | Gravity.LEFT, -2, -2, 4);
            }
            void bind(Swaps.Card card) {
                art.bind(card);
                badge.setTextColor(tint(card));
                badge.setText(colorWild(card.type + "  ·  P" + card.power));
            }
        }
        void picker() {
            tab(true);
            LinearLayout row = box(true), left = box(false), right = box(false);
            grow(content, row, 1);
            grow(row, left, 1.55f);
            space(row, 16, 0);
            grow(row, right, 1);
            LinearLayout filters = box(true), search = box(true);
            search.setBackground(shape(PANEL, 10));
            query = new EditText(a);
            query.setTextSize(14);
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
            clear.setTextSize(20);
            clear.setContentDescription("Clear search");
            clear.setVisibility(View.GONE);
            search.addView(clear);
            grow(filters, search, 1);
            space(filters, 8, 0);
            setButton = button("", v -> browseSets(false, null));
            setButton.setTextColor(MINT);
            setButton.setTextSize(13);
            setButton.setPadding(dp(5), 0, dp(5), 0);
            filters.addView(setButton, dp(130), -1);
            left.addView(filters, -1, dp(40));
            space(left, 0, 8);
            list = grid();
            list.setColumnWidth(dp(92));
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
            tileHeight = dp(114);
            list.setAdapter(results);
            list.addOnLayoutChangeListener((v, l,t,r,b,ol,ot,or,ob) -> {
                if (v != list || b <= t || b - t == ob - ot) return;
                int rows = Math.max(1, (b - t + dp(8)) / dp(104));
                int height = Math.min(dp(150), (b - t + dp(8)) / rows - dp(8));
                // Rebinding during GridView's own layout can clear its first page.
                if (height != tileHeight) v.post(() -> {
                    if (v == list && results != null) {
                        tileHeight = height;
                        results.notifyDataSetChanged();
                    }
                });
            });
            right.setBackground(shape(0xff171c30, 14));
            right.setPadding(dp(10), dp(6), dp(10), dp(10));
            step = line("", 14, INK, true);
            right.addView(step, -1, dp(29));
            space(right, 0, 4);
            slots = box(true);
            grow(right, slots, 1);
            pickerHint = label("", 12, MUTED, false);
            pickerHint.setGravity(Gravity.CENTER);
            right.addView(pickerHint, -1, dp(36));
            commit = button("Compare cards", v -> {
                if (first != null && second != null) compare(first, second, true);
            });
            right.addView(commit, -1, dp(42));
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
        GridView grid() {
            GridView g = new GridView(a);
            g.setNumColumns(GridView.AUTO_FIT);
            g.setHorizontalSpacing(dp(8));
            g.setVerticalSpacing(dp(8));
            g.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);
            g.setVerticalScrollBarEnabled(true);
            return g;
        }
        void select(Swaps.Card card) {
            hideKeyboard();
            if (swaps.used(card.cti)) {
                Toast.makeText(a, "Remove this card’s swap in Saved first.", Toast.LENGTH_SHORT).show();
                return;
            }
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
            for (Swaps.Card c : source) if (c.matches(terms)) results.items.add(c);
            setButton.setText((setName == null ? "All sets" : setName) + " (" + results.getCount() + ")  ▾");
            results.notifyDataSetChanged();
            if (!results.items.isEmpty()) list.setSelection(0);
        }
        void refresh() {
            slots.removeAllViews();
            step.setText(first == null ? "Choose two cards" :
                    second == null ? "Choose a second card" : "Your swap");
            for (int i = 0; i < 2; i++) {
                if (i == 1) space(slots, 8, 0);
                Swaps.Card card = i == 0 ? first : second;
                LinearLayout item = box(false);
                item.setGravity(Gravity.CENTER);
                grow(slots, item, 1);
                if (card == null) {
                    boolean next = i == 0 || first != null;
                    GradientDrawable border = shape(PANEL, 10);
                    border.setStroke(dp(1), next ? 0xff518b92 : EDGE, dp(5), dp(4));
                    item.setBackground(border);
                    TextView plus = label("+", 24, next ? MINT : MUTED, false);
                    plus.setGravity(Gravity.CENTER);
                    plus.setBackground(shape(next ? 0xff164148 : EDGE, 18));
                    item.addView(plus, dp(36), dp(36));
                    space(item, 0, 8);
                    TextView prompt = label(i == 0 ? "First card" : "Second card", 12, MUTED, true);
                    prompt.setGravity(Gravity.CENTER);
                    item.addView(prompt);
                    item.setOnClickListener(v -> {
                        query.requestFocus();
                        ((InputMethodManager) a.getSystemService(INPUT_METHOD_SERVICE))
                                .showSoftInput(query, InputMethodManager.SHOW_IMPLICIT);
                    });
                } else {
                    Face face = new Face();
                    face.bind(card);
                    face.art.setScaleType(ImageView.ScaleType.FIT_CENTER);
                    // The selected card can be much taller than it is wide on tablets.
                    FrameLayout holder = new FrameLayout(a) {
                        @Override protected void onMeasure(int w, int h) {
                            int size = Math.min(dp(256), Math.min(MeasureSpec.getSize(w), MeasureSpec.getSize(h)));
                            int exact = MeasureSpec.makeMeasureSpec(size, MeasureSpec.EXACTLY);
                            super.onMeasure(exact, exact);
                        }
                    };
                    holder.addView(face, -1, -1);
                    grow(item, holder, 1);
                    TextView close = button("×", v -> remove(card));
                    close.setPadding(0, 0, 0, 0);
                    close.setBackground(shape(0xee101323, 15));
                    close.setTextSize(19);
                    close.setContentDescription("Remove " + card.title);
                    overlay(face, close, Gravity.TOP | Gravity.RIGHT, dp(38), dp(38), 4);
                    space(item, 0, 5);
                    item.addView(line(card.title, 13, INK, true), -1, dp(17));
                    item.addView(line(card.artist, 11, MUTED, false), -1, dp(15));
                    item.addView(line(card.playlist + "  ·  #" + card.number, 11, MINT, false), -1, dp(15));
                    item.setContentDescription("Preview " + describe(card));
                    item.setOnClickListener(v -> preview(card, true));
                }
            }
            pickerHint.setText(second == null ? "Tap to choose. Hold to preview."
                    : "Use × to remove a card before replacing it.");
            commit.setVisibility(second == null ? View.GONE : View.VISIBLE);
            commit.setBackground(shape(MINT, 10));
            commit.setTextColor(BG);
            results.notifyDataSetChanged();
        }

        final class Tile extends LinearLayout {
            final Face face = new Face();
            final TextView name = line("", 12, INK, true), sub = line("", 11, MUTED, false);
            final TextView state = line("", 11, BG, true);
            Tile() {
                super(a);
                setOrientation(VERTICAL);
                grow(this, face, 1);
                state.setPadding(dp(5), dp(2), dp(5), dp(2));
                overlay(face, state, Gravity.TOP | Gravity.RIGHT, -2, -2, 4);
                space(this, 0, 3);
                addView(name, -1, dp(16));
                addView(sub, -1, dp(14));
            }
            void bind(Swaps.Card card) {
                setLayoutParams(new AbsListView.LayoutParams(-1, tileHeight));
                face.bind(card);
                name.setText(card.title);
                sub.setText(card.playlist + "  ·  #" + card.number);
                boolean picked = card == first || card == second, busy = swaps.used(card.cti);
                state.setVisibility(picked || busy ? VISIBLE : GONE);
                state.setText(busy ? "Saved" : card == first ? "✓ 1" : "✓ 2");
                state.setBackground(shape(busy ? MUTED : MINT, 5));
                setAlpha(busy ? 0.62f : 1);
                name.setTextColor(picked ? MINT : INK);
                setContentDescription(describe(card) + (busy ? ", saved" : picked ? ", selected" : ""));
            }
        }
        final class Results extends BaseAdapter {
            final ArrayList<Swaps.Card> items = new ArrayList<>();
            public int getCount() { return items.size(); }
            public Swaps.Card getItem(int i) { return items.get(i); }
            public long getItemId(int i) { return i; }
            public View getView(int i, View old, ViewGroup parent) {
                Tile tile = old == null ? new Tile() : (Tile) old;
                tile.bind(getItem(i));
                return tile;
            }
        }

        Dialog sheet(LinearLayout root) {
            Dialog sheet = new Dialog(a, android.R.style.Theme_Material_NoActionBar_Fullscreen);
            root.setBackgroundColor(BG);
            root.setPadding(dp(16), dp(10), dp(16), dp(12));
            sheet.setContentView(root);
            sheet.getWindow().getDecorView().setSystemUiVisibility(
                    dialog.getWindow().getDecorView().getSystemUiVisibility());
            return sheet;
        }
        Cover symbol(Swaps.Card front) {
            Cover symbol = new Cover(a);
            round(symbol, 0xff000000, 8);
            symbol.setPadding(dp(4), dp(4), dp(4), dp(4));
            symbol.load("@" + front.icon);
            return symbol;
        }
        void browseSets(boolean whole, Swaps.Card from) {
            hideKeyboard();
            LinearLayout root = box(false), header = box(true);
            Dialog sheet = sheet(root);
            if (from != null) {
                header.addView(symbol(from), dp(40), dp(40));
                space(header, 10, 0);
            }
            String title = !whole ? "Browse sets" : from == null ? "Choose the first set"
                    : "Swap " + from.playlist + " with…";
            grow(header, line(title, 20, INK, true), 1);
            if (!whole) {
                TextView all = button("All " + swaps.cards.size() + " cards", v -> {
                    setName = null;
                    query.setText("");
                    sheet.dismiss();
                });
                all.setTextColor(MINT);
                header.addView(all);
            } else if (from != null) {
                header.addView(button("Back", v -> {
                    sheet.dismiss();
                    browseSets(true, null);
                }));
                sheet.setOnCancelListener(d -> browseSets(true, null));
            }
            space(header, 10, 0);
            header.addView(button(whole ? "Cancel" : "Back", v -> sheet.dismiss()));
            root.addView(header, -1, dp(42));
            space(root, 0, 8);
            HorizontalScrollView rail = new HorizontalScrollView(a);
            LinearLayout chips = box(true);
            rail.addView(chips, -2, -1);
            root.addView(rail, -1, dp(38));
            space(root, 0, 10);
            GridView sets = grid();
            sets.setColumnWidth(dp(190));
            ArrayList<List<Swaps.Card>> visible = new ArrayList<>();
            BaseAdapter adapter = new BaseAdapter() {
                public int getCount() { return visible.size(); }
                public List<Swaps.Card> getItem(int i) { return visible.get(i); }
                public long getItemId(int i) { return i; }
                public View getView(int i, View old, ViewGroup parent) {
                    List<Swaps.Card> set = getItem(i);
                    Swaps.Card front = set.get(0);
                    boolean selected = whole ? front == from : front.playlist.equals(setName);
                    int used = swaps.reserved(front.playlist);
                    boolean unavailable = whole && (set.size() != 15 || used > 0);
                    LinearLayout tile = box(true);
                    tile.setLayoutParams(new AbsListView.LayoutParams(-1, dp(68)));
                    tile.setPadding(dp(7), 0, dp(7), 0);
                    tile.setBackground(shape(selected ? 0xff163d42 : PANEL, 10));
                    Cover cover = new Cover(a);
                    round(cover, EDGE, 6);
                    cover.bind(front);
                    tile.addView(cover, dp(54), dp(54));
                    space(tile, 10, 0);
                    LinearLayout text = box(false);
                    grow(tile, text, 1);
                    text.addView(line(front.playlist + (selected ? "  ✓" : ""), 15,
                            selected ? MINT : INK, true), -1, dp(21));
                    String series = front.category;
                    if ("Playlist".equals(series)) series = "Season " + front.season;
                    String detail = series + "  ·  " + set.size() + " cards";
                    if (unavailable) detail = set.size() != 15 ? set.size() + " cards · Singles only"
                            : used + " of 15 in Saved";
                    text.addView(line(detail, 11, unavailable ? GOLD : MUTED, false), -1, dp(18));
                    space(tile, 4, 0);
                    tile.addView(symbol(front), dp(36), dp(36));
                    if (unavailable) tile.setAlpha(0.65f);
                    return tile;
                }
            };
            sets.setAdapter(adapter);
            sets.setOnItemClickListener((parent, v, pos, id) -> {
                List<Swaps.Card> set = visible.get(pos);
                Swaps.Card front = set.get(0);
                if (whole && (set.size() != 15 || swaps.reserved(front.playlist) > 0 || from == front)) {
                    String why = set.size() != 15 ? "Only 15-card sets can swap as a group."
                            : from == front ? "Choose a different set."
                            : "Remove this set’s existing swaps in Saved first.";
                    Toast.makeText(a, why, Toast.LENGTH_SHORT).show();
                    return;
                }
                sheet.dismiss();
                if (!whole) {
                    setName = front.playlist;
                    query.setText("");
                } else if (from == null) browseSets(true, front);
                else compareSets(swaps.match(from.playlist, front.playlist), true);
            });
            grow(root, sets, 1);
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
                chip.setTextSize(13);
                chip.setPadding(dp(9), 0, dp(9), 0);
                chips.addView(chip, -2, -1);
                space(chips, 6, 0);
            }
            chips.getChildAt(0).performClick();
            sheet.show();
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

        View cardFace(Swaps.Card card, boolean compact, boolean large) {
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
            if ("Wild".equals(card.type)) {
                GradientDrawable rainbow = new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,
                        new int[]{0xffffd160, 0xffff929e, 0xff80c9ff, 0xff79efab});
                rainbow.setCornerRadius(dp(15));
                face.setBackground(rainbow);
            } else round(face, tint(card), 15);
            face.setRotation(-3);
            face.setElevation(dp(9));
            face.setContentDescription(describe(card) + ", number " + card.number + ", enlarge artwork");
            face.setOnClickListener(v -> enlarge(card));
            face.setFocusable(true);
            overlay(display, face, Gravity.CENTER, -2, -2, 0);

            LinearLayout strip = box(true);
            int inset = dp(compact ? 5 : 9), icon = dp(large ? 26 : 21);
            strip.setPadding(inset, 0, inset, 0);
            String mark = card.fx() || "Wild".equals(card.type) ? card.type : card.instruments;
            strip.addView(new PreviewIcon(a, mark, BG), icon, icon);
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
            grow(row, text, 1);
            body.addView(row, new LinearLayout.LayoutParams(-1, -2, 1));
        }

        void preview(Swaps.Card card, boolean picking) {
            hideKeyboard();
            LinearLayout root = box(true), details = box(false);
            Dialog sheet = sheet(root);
            root.setPadding(0, 0, 0, 0);
            // DisplayMetrics can exclude the hidden Android navigation bar.
            View window = dialog.getWindow().getDecorView();
            boolean compact = window.getHeight() < dp(340) || window.getWidth() < dp(620);
            boolean large = !compact && window.getHeight() >= dp(480) && window.getWidth() >= dp(760);
            int pad = dp(compact ? 12 : large ? 28 : 18);
            int size = compact ? 13 : large ? 18 : 15;
            grow(root, cardFace(card, compact, large), 42);
            grow(root, details, 58);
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
            TextView close = button("Close", v -> sheet.dismiss());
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
            if (picking && !swaps.used(card.cti)) {
                boolean chosen = card == first || card == second;
                TextView pick = button(chosen ? "Remove from pair" : "Choose card", v -> {
                    sheet.dismiss();
                    select(card);
                });
                pick.setTextColor(BG);
                pick.setBackground(shape(MINT, 10));
                pick.setTextSize(size + 1);
                space(details, 0, compact ? 7 : 12);
                details.addView(pick, -1, dp(large ? 52 : 44));
            }
            sheet.show();
        }

        View savedCard(Swaps.Card card, Swaps.Plan plan) {
            LinearLayout row = box(true), text = box(false);
            Cover art = plan.isSet() ? symbol(card) : new Cover(a);
            if (!plan.isSet()) {
                round(art, EDGE, 7);
                art.bind(card);
            }
            row.addView(art, dp(48), dp(48));
            space(row, 8, 0);
            grow(row, text, 1);
            if (plan.isSet()) {
                text.addView(line(card.playlist, 15, INK, true), -1, dp(21));
                text.addView(line("Full set  ·  15 pairs", 11, MINT, false), -1, dp(18));
                row.setOnClickListener(v -> compareSets(plan, false));
            } else {
                text.addView(line(card.title, 14, INK, true), -1, dp(19));
                text.addView(line(code(card), 11, MUTED, false), -1, dp(16));
                text.addView(partLine(card, card.type + "  ·  Power " + card.power, 12), -1, dp(17));
                row.setContentDescription("Compare swap for " + describe(card));
                row.setOnClickListener(v -> compare(plan.left.get(0), plan.right.get(0), false));
            }
            return row;
        }

        void beginComparison() {
            closeComparison();
            hideKeyboard();
            for (int i = 0; i < content.getChildCount(); i++) content.getChildAt(i).setVisibility(View.GONE);
            comparison = box(false);
            grow(content, comparison, 1);
        }
        // One panel per physical card. Only the printed card gets artwork.
        // The two text blocks describe what this same card plays off and on.
        View identity(Swaps.Card card, boolean after, boolean tall, boolean large) {
            LinearLayout detail = box(false);
            int align = tall ? Gravity.CENTER : Gravity.CENTER_VERTICAL;
            detail.setGravity(align);
            if (after) detail.setBackground(shape(0xff163d42, 10));
            detail.setPadding(dp(8), 0, dp(8), 0);
            TextView state = line(after ? "Plays as" : "Printed", large ? 16 : 12, after ? MINT : MUTED, true);
            TextView title = label(card.title, large ? 23 : 15, INK, true);
            title.setMaxLines(2);
            title.setIncludeFontPadding(false);
            title.setEllipsize(TextUtils.TruncateAt.END);
            TextView part = partLine(card, card.type + "  ·  Power " + card.power, large ? 18 : 13);
            for (TextView text : new TextView[]{state, title, part}) {
                text.setGravity(align);
                detail.addView(text, -1, -2);
                if (text != part) space(detail, 0, large ? 5 : 2);
            }
            detail.setContentDescription((after ? "Plays as " : "Printed ") + describe(card));
            detail.setOnClickListener(v -> preview(card, false));
            return detail;
        }

        View swapPanel(Swaps.Card printed, Swaps.Card plays, int width, int height) {
            boolean tall = height >= dp(365), large = height >= dp(525);
            LinearLayout panel = box(false), header = box(true);
            panel.setGravity(Gravity.CENTER);
            panel.setPadding(dp(10), dp(6), dp(10), dp(10));
            panel.setBackground(shape(PANEL, 16));
            header.setGravity(Gravity.CENTER);
            int icon = dp(large ? 38 : 26);
            header.addView(symbol(printed), icon, icon);
            space(header, 8, 0);
            header.addView(line(code(printed), large ? 19 : 14, INK, true), -2, -1);
            int head = dp(large ? 62 : 38);
            panel.addView(header, -1, head);

            LinearLayout body = box(!tall), details = box(false);
            body.setGravity(Gravity.CENTER);
            grow(panel, body, 1);
            String change = printed.warning(plays);
            int noteHeight = 0;
            if (!change.isEmpty()) {
                noteHeight = dp(large ? 48 : 30);
                space(panel, 0, 4);
                TextView note = line(change, large ? 17 : 13, GOLD, true);
                note.setGravity(Gravity.CENTER);
                note.setBackground(shape(0xff48331f, 8));
                note.setContentDescription("Change for " + printed.id + ": " + change);
                panel.addView(note, -1, noteHeight - dp(4));
            }
            int room = height - head - dp(16) - noteHeight;
            int art = tall ? Math.min(Math.min(dp(320), width - dp(24)), room - dp(large ? 240 : 175))
                    : Math.min(Math.min(width * 42 / 100, dp(190)), room);
            Cover cover = new Cover(a);
            round(cover, EDGE, 10);
            cover.bind(printed);
            cover.setScaleType(ImageView.ScaleType.FIT_CENTER);
            cover.setContentDescription("Preview " + describe(printed));
            cover.setOnClickListener(v -> preview(printed, false));
            body.addView(cover, art, art);
            if (!tall) space(body, 6, 0);
            grow(body, details, 1);
            grow(details, identity(printed, false, tall, large), 1);
            grow(details, identity(plays, true, tall, large), 1);
            return panel;
        }

        void compare(Swaps.Card left, Swaps.Card right, boolean editing) {
            beginComparison();
            FrameLayout stage = new FrameLayout(a);
            grow(comparison, stage, 1);
            int width = Math.min(dp(1030), content.getWidth());
            int height = Math.min(dp(680), content.getHeight() - dp(50));
            int gap = dp(width >= dp(900) ? 68 : 38);
            int panelWidth = (width - gap) / 2;
            LinearLayout panels = box(true);
            overlay(stage, panels, Gravity.CENTER, width, height, 0);
            grow(panels, swapPanel(left, right, panelWidth, height), 1);
            TextView arrow = label("⇄", width >= dp(900) ? 34 : 23, MINT, true);
            arrow.setGravity(Gravity.CENTER);
            panels.addView(arrow, gap, -1);
            grow(panels, swapPanel(right, left, panelWidth, height), 1);
            space(comparison, 0, 8);
            LinearLayout actions = box(true);
            comparison.addView(actions, -1, dp(42));
            actions.addView(button(editing ? "Change cards" : "Back to saved", v -> closeComparison()));
            boolean enabled = swaps.enabled(left.cti);
            TextView hint = label(editing ? "Lift and replace both cards to apply."
                    : enabled ? "On · Cards play as swapped" : "Off · Cards play as printed", 12, MUTED, false);
            hint.setGravity(Gravity.CENTER);
            grow(actions, hint, 1);
            TextView apply = button(editing ? "Swap cards" : enabled ? "Turn off" : "Turn on", v -> {
                closeComparison();
                if (editing) {
                    swaps.add(left.cti, right.cti);
                    first = second = null;
                } else swaps.setEnabled(left.cti, !enabled);
                save();
            });
            apply.setTextColor(BG);
            apply.setBackground(shape(MINT, 10));
            actions.addView(apply, dp(138), -1);
        }
        void closeComparison() {
            if (comparison == null) return;
            content.removeView(comparison);
            comparison = null;
            for (int i = 0; i < content.getChildCount(); i++) content.getChildAt(i).setVisibility(View.VISIBLE);
            highlight(pickingCards ? choose : savedTab);
        }

        View setSummary(List<Swaps.Card> cards) {
            LinearLayout header = box(true), text = box(false);
            header.setBackground(shape(PANEL, 10));
            header.setPadding(dp(7), 0, dp(6), 0);
            Swaps.Card firstCard = cards.get(0);
            header.addView(symbol(firstCard), dp(43), dp(43));
            space(header, 8, 0);
            grow(header, text, 1);
            text.addView(line(firstCard.playlist + "  ·  " + firstCard.category, 14, INK, true), -1, dp(19));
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
            LinearLayout row = box(true), text = box(false);
            Cover art = new Cover(a);
            round(art, EDGE, 6);
            art.bind(card);
            row.addView(art, dp(40), dp(40));
            space(row, 8, 0);
            grow(row, text, 1);
            text.addView(line("#" + card.number + "  " + card.title, 13, INK, true), -1, dp(19));
            String caption = card.type + "  ·  Power " + card.power;
            SpannableStringBuilder fields = new SpannableStringBuilder(colorWild(caption));
            if (!card.type.equals(partner.type))
                fields.setSpan(new UnderlineSpan(), 0, card.type.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            if (card.powerWarning(partner))
                fields.setSpan(new UnderlineSpan(), caption.indexOf("Power"), caption.length(),
                        Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            TextView part = line("", 12, tint(card), true);
            part.setText(fields);
            text.addView(part, -1, dp(18));
            row.setContentDescription("Preview " + describe(card));
            row.setOnClickListener(v -> preview(card, false));
            return row;
        }
        void compareSets(Swaps.Plan plan, boolean editing) {
            beginComparison();
            if (editing) highlight(setTab);
            LinearLayout header = box(true), status = box(true);
            grow(header, setSummary(plan.left), 1);
            TextView both = label("⇄", 20, MINT, true);
            both.setGravity(Gravity.CENTER);
            header.addView(both, dp(34), -1);
            grow(header, setSummary(plan.right), 1);
            comparison.addView(header, -1, dp(55));
            comparison.addView(status, -1, dp(37));
            ListView matches = new ListView(a);
            matches.setDivider(new ColorDrawable(EDGE));
            matches.setDividerHeight(1);
            grow(comparison, matches, 1);
            ArrayList<Integer> all = new ArrayList<>(), changed = new ArrayList<>();
            for (int i = 0; i < plan.left.size(); i++) {
                all.add(i);
                if (plan.changed(i)) changed.add(i);
            }
            String summary = changed.isEmpty() ? (plan.fxPowerChanges == 0
                    ? "All 15 pairs match color and power" : "All 15 colors match")
                    : plan.colorChanges + " color change" + (plan.colorChanges == 1 ? "" : "s")
                    + (plan.powerChanges == 0 ? "" : "   ·   " + plan.powerChanges + " power change"
                        + (plan.powerChanges == 1 ? "" : "s"));
            TextView counts = line(changed.isEmpty() ? summary : "15 pairs   ·   " + summary,
                    12, changed.isEmpty() ? MUTED : GOLD, true);
            grow(status, counts, 1);
            CheckBox differences = new CheckBox(a);
            differences.setText("Show differences");
            differences.setButtonTintList(ColorStateList.valueOf(MINT));
            differences.setTextColor(INK);
            differences.setTextSize(12);
            if (!changed.isEmpty()) status.addView(differences);
            BaseAdapter adapter = new BaseAdapter() {
                List<Integer> indices() { return differences.isChecked() ? changed : all; }
                public int getCount() { return indices().size(); }
                public Integer getItem(int i) { return indices().get(i); }
                public long getItemId(int i) { return i; }
                public View getView(int i, View old, ViewGroup parent) {
                    int index = getItem(i);
                    Swaps.Card left = plan.left.get(index), right = plan.right.get(index);
                    LinearLayout row = box(true);
                    row.setLayoutParams(new AbsListView.LayoutParams(-1, dp(49)));
                    row.setPadding(dp(5), 0, dp(5), 0);
                    grow(row, matchCard(left, right), 1);
                    TextView arrow = label("⇄", 18, plan.changed(index) ? GOLD : MUTED, true);
                    arrow.setGravity(Gravity.CENTER);
                    row.addView(arrow, dp(34), -1);
                    grow(row, matchCard(right, left), 1);
                    return row;
                }
            };
            matches.setAdapter(adapter);
            differences.setOnCheckedChangeListener((v, checked) -> {
                counts.setText((checked ? "Showing " + changed.size() + " of 15" : "15 pairs") + "   ·   " + summary);
                adapter.notifyDataSetChanged();
                matches.setSelection(0);
            });
            space(comparison, 0, 6);
            LinearLayout actions = box(true);
            actions.addView(button(editing ? "Change sets" : "Back to saved", v -> {
                closeComparison();
                if (editing) browseSets(true, plan.left.get(0));
            }));
            boolean enabled = swaps.enabled(plan.id());
            TextView hint = label(editing ? (plan.fxPowerChanges > 0 ? "FX use their new powers."
                    : "Lift and replace cards after changes.")
                    : enabled ? "On · Sets play as swapped" : "Off · Sets play as printed", 12, MUTED, false);
            hint.setGravity(Gravity.CENTER);
            grow(actions, hint, 1);
            TextView apply = button(editing ? "Swap all 15 pairs" : enabled ? "Turn off set swap" : "Turn on set swap", v -> {
                closeComparison();
                if (editing) {
                    swaps.add(plan);
                    first = second = null;
                } else swaps.setEnabled(plan.id(), !enabled);
                save();
            });
            apply.setBackground(shape(MINT, 10));
            apply.setTextColor(BG);
            actions.addView(apply);
            comparison.addView(actions, -1, dp(42));
        }

        void save() {
            String changed = swaps.save();
            if (prefs.edit().putString("pairs", changed).commit()) {
                saved = changed;
                swaps.publish(shared);
                updateHandle();
            } else {
                swaps.restore(saved);
                prefs.edit().putString("pairs", saved).apply();
                Toast.makeText(a, "Could not save swaps. Check device storage.", Toast.LENGTH_LONG).show();
            }
            int pos = pairs == null ? 0 : pairs.getFirstVisiblePosition();
            int top = pairs == null || pairs.getChildCount() == 0 ? 0 : pairs.getChildAt(0).getTop();
            manage();
            if (pairs != null) pairs.setSelectionFromTop(Math.min(pos, swaps.count() - 1), top);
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
            grow(caption, label("Off keeps a swap saved. Remove frees its cards.\nLift and replace cards after changes.",
                    13, MUTED, false), 1);
            TextView reset = button("Restore all", v -> new AlertDialog.Builder(a)
                    .setTitle("Remove all saved swaps?")
                    .setMessage("This removes all saved swaps, including those turned off. Your collection stays intact.")
                    .setNegativeButton("Cancel", null)
                    .setPositiveButton("Restore all", (d, which) -> { swaps.clear(); save(); }).show());
            reset.setTextColor(GOLD);
            caption.addView(reset);
            content.addView(caption, -1, dp(48));
            pairs = new ListView(a);
            pairs.setDivider(new ColorDrawable(EDGE));
            pairs.setDividerHeight(1);
            pairs.setAdapter(new BaseAdapter() {
                final List<Integer> ids = swaps.savedIds();
                public int getCount() { return ids.size(); }
                public Integer getItem(int pos) { return ids.get(pos); }
                public long getItemId(int pos) { return getItem(pos); }
                public View getView(int pos, View old, ViewGroup parent) {
                    int id = getItem(pos);
                    LinearLayout row = box(true);
                    row.setLayoutParams(new AbsListView.LayoutParams(-1, dp(68)));
                    Swaps.Plan plan = swaps.plan(id);
                    Swaps.Card left = plan.left.get(0), right = plan.right.get(0);
                    boolean on = swaps.enabled(id);
                    grow(row, savedCard(left, plan), 1);
                    TextView arrows = label("⇄", 22, on ? MINT : MUTED, true);
                    arrows.setGravity(Gravity.CENTER);
                    row.addView(arrows, dp(34), -2);
                    grow(row, savedCard(right, plan), 1);
                    space(row, 10, 0);
                    Switch toggle = new Switch(a);
                    toggle.setShowText(false);
                    toggle.setText(on ? "On" : "Off");
                    toggle.setTextColor(on ? MINT : MUTED);
                    toggle.setTextSize(13);
                    toggle.setSwitchPadding(dp(6));
                    toggle.setChecked(on);
                    toggle.setContentDescription(plan.isSet() ? "Swap sets " + left.playlist + " and " + right.playlist
                            : "Swap " + left.title + " and " + right.title);
                    toggle.setOnCheckedChangeListener((v, checked) -> {
                        swaps.setEnabled(id, checked);
                        save();
                    });
                    row.addView(toggle, -2, dp(48));
                    space(row, 12, 0);
                    row.addView(button("Remove", v -> {
                        if (!plan.isSet()) {
                            swaps.remove(id);
                            save();
                            return;
                        }
                        new AlertDialog.Builder(a)
                                .setTitle("Remove " + left.playlist + " ⇄ " + right.playlist + "?")
                                .setMessage("This deletes all 15 pairs. To keep them for later, switch the set off instead.")
                                .setNegativeButton("Cancel", null)
                                .setPositiveButton("Remove", (d, which) -> { swaps.remove(id); save(); }).show();
                    }));
                    return row;
                }
            });
            grow(content, pairs, 1);
        }
    }
}
