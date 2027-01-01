package com.hasbro.dropmix.preservation;

import android.app.Activity;
import android.app.PendingIntent;
import android.content.*;
import android.content.pm.*;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;

import java.io.*;
import java.nio.ByteBuffer;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** One update check per game launch. UI and installer transitions run on the main thread. */
public final class Updater {
    enum State { IDLE, DETAILS, DOWNLOADING, VERIFYING, READY, SETTINGS, STAGING, INSTALLING, FAILED }
    private static final String PACKAGE = "com.hasbro.dropmix";
    private final Golden app;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Launch launch = new Launch();
    private final Runnable check = this::checkWhenReady;
    private Activity activity;
    private Runnable render;
    private ByteBuffer shared;
    private Transfer transfer;
    private Intent confirmation;
    private int sessionId = -1;
    Release release;
    State state = State.IDLE;
    int percent;

    Updater(Golden app) { this.app = app; }

    // The first byte signals catalog loading. Only the second byte signals
    // SplashScreenComplete. Never infer game readiness from elapsed uptime.
    static final class Launch {
        private long due = -1;
        private boolean checked;

        long delay(ByteBuffer map, long now) {
            if (checked || map == null) return -1;
            if (due < 0) {
                if (map.get(1) != 1) return 250;
                due = now + 5000;
            }
            if (now < due) return due - now;
            checked = true;
            return 0;
        }
    }

    void resume(Activity a, ByteBuffer map, Runnable refresh) {
        activity = a;
        shared = map;
        render = refresh;
        main.removeCallbacks(check);
        main.post(check);
        if (state == State.READY || state == State.SETTINGS) requestInstall();
        refresh.run();
        confirmIfVisible();
    }

    void pause(Activity a) {
        if (a != activity) return;
        main.removeCallbacks(check);
        activity = null;
        render = null;
    }

    private void checkWhenReady() {
        if (activity == null || activity.isFinishing() || activity.isDestroyed()) return;
        long delay = launch.delay(shared, SystemClock.uptimeMillis());
        if (delay < 0) return;
        if (delay > 0) {
            main.postDelayed(check, delay);
            return;
        }
        worker.execute(() -> {
            try {
                File stale = apk();
                if (stale.exists()) stale.delete();
                PackageManager pm = app.getPackageManager();
                if (!official(pm.getPackageInfo(app.getPackageName(), signatureFlags()))) return;
                Release result = Release.latest();
                if (result != null) main.post(() -> {
                    release = result;
                    refresh();
                });
            } catch (Exception failure) {
                // Keep automatic check failures out of the game UI.
                AppLog.error("Update check failed", failure);
            }
        });
    }

    static int signatureFlags() {
        return Build.VERSION.SDK_INT >= 28
                ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
    }

    static boolean official(PackageInfo info) {
        if (info == null || !PACKAGE.equals(info.packageName)) return false;
        Signature[] signers = Build.VERSION.SDK_INT >= 28
                ? (info.signingInfo == null ? null : info.signingInfo.getApkContentsSigners())
                : info.signatures;
        return signers != null && signers.length == 1 && BuildConfig.RELEASE_CERT.equals(
                Release.hex(Release.sha256().digest(signers[0].toByteArray())));
    }

    private void refresh() {
        if (render != null) render.run();
    }

    private void show(State next) {
        if (state != next) AppLog.info("App update " + next);
        state = next;
        refresh();
    }

    void open() {
        if (release != null && state == State.IDLE) show(State.DETAILS);
    }

    private File apk() { return new File(app.getCacheDir(), Release.APK); }

    private final class Transfer implements Release.Progress {
        volatile boolean cancelled;
        int last = -1;

        @Override public void report(long bytes) throws IOException {
            if (cancelled) throw new InterruptedIOException();
            int value = (int) (bytes * 100 / release.size);
            if (value == last) return;
            last = value;
            main.post(() -> {
                if (transfer == this && state == State.DOWNLOADING) {
                    percent = value;
                    refresh();
                }
            });
        }

        void download() {
            try {
                File file = apk();
                release.download(file, this);
                if (cancelled) return;
                main.post(() -> { if (transfer == this) show(State.VERIFYING); });
                PackageInfo info = app.getPackageManager().getPackageArchiveInfo(
                        file.getAbsolutePath(), signatureFlags());
                if (!official(info)) throw new IOException("Unexpected package or signer");
                main.post(() -> {
                    if (transfer == this) {
                        state = State.READY;
                        requestInstall();
                    }
                });
            } catch (Exception failure) {
                AppLog.error("Update download or verification failed", failure);
                main.post(() -> { if (transfer == this) fail(); });
            }
        }
    }

    void download() {
        if (state != State.DETAILS && state != State.FAILED) return;
        percent = 0;
        transfer = new Transfer();
        show(State.DOWNLOADING);
        worker.execute(transfer::download);
    }

    void cancel() {
        if (state == State.STAGING || state == State.INSTALLING) return;
        clear();
        show(State.IDLE);
    }

    private void clear() {
        if (transfer != null) {
            transfer.cancelled = true;
            transfer = null;
            // The single worker closes the file before deleting it or starting a retry.
            worker.execute(() -> apk().delete());
        }
        sessionId = -1;
        confirmation = null;
    }

    private void fail() {
        clear();
        show(State.FAILED);
    }

    private boolean allowed() {
        return Build.VERSION.SDK_INT < 26 || app.getPackageManager().canRequestPackageInstalls();
    }

    private void requestInstall() {
        if (activity == null) return; // resume() continues with the verified file
        try {
            if (allowed()) {
                stage();
            } else if (state == State.SETTINGS) {
                cancel(); // the player returned without granting access
            } else {
                show(State.SETTINGS);
                activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + PACKAGE)));
            }
        } catch (RuntimeException unavailable) {
            AppLog.error("Update settings unavailable", unavailable);
            fail();
        }
    }

    private void stage() {
        show(State.STAGING);
        worker.execute(() -> {
            PackageInstaller installer = app.getPackageManager().getPackageInstaller();
            int id = -1;
            try {
                PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(
                        PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                params.setAppPackageName(PACKAGE);
                params.setSize(release.size);
                if (Build.VERSION.SDK_INT >= 31)
                    params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED);
                id = installer.createSession(params);
                try (PackageInstaller.Session session = installer.openSession(id);
                     InputStream in = new FileInputStream(apk());
                     OutputStream out = session.openWrite("base.apk", 0, release.size)) {
                    // Recheck bytes when copying from cache, including after a Settings round trip.
                    release.copy(in, out, bytes -> {});
                    session.fsync(out);
                }
                int ready = id;
                main.post(() -> commit(installer, ready));
            } catch (Exception failure) {
                AppLog.error("Update staging failed", failure);
                if (id >= 0) abandon(installer, id);
                main.post(this::fail);
            } finally {
                apk().delete();
            }
        });
    }

    private static void abandon(PackageInstaller installer, int id) {
        try { installer.abandonSession(id); } catch (RuntimeException ignored) {}
    }

    private void commit(PackageInstaller installer, int id) {
        sessionId = id;
        try (PackageInstaller.Session session = installer.openSession(id)) {
            Intent status = new Intent(app, InstallStatus.class);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            // PackageInstaller fills in status, session ID and the system confirmation intent.
            if (Build.VERSION.SDK_INT >= 31) flags |= PendingIntent.FLAG_MUTABLE;
            PendingIntent callback = PendingIntent.getBroadcast(app, id, status, flags);
            session.commit(callback.getIntentSender());
            show(State.INSTALLING);
        } catch (Exception failure) {
            AppLog.error("Update install failed", failure);
            worker.execute(() -> abandon(installer, id));
            fail();
        }
    }

    // Explicit, non-exported receiver. Never launch installer UI from the background.
    public static final class InstallStatus extends BroadcastReceiver {
        @Override public void onReceive(Context context, Intent intent) {
            Golden app = (Golden) context.getApplicationContext();
            app.updates.status(intent);
        }
    }

    private void status(Intent intent) {
        if (sessionId < 0 || intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1) != sessionId) return;
        int result = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        AppLog.info("App installer status=" + result);
        if (result == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            confirmation = intent.getParcelableExtra(Intent.EXTRA_INTENT);
            if (confirmation == null) fail();
            else confirmIfVisible();
        } else if (result == PackageInstaller.STATUS_SUCCESS || result == PackageInstaller.STATUS_FAILURE_ABORTED) {
            if (result == PackageInstaller.STATUS_SUCCESS) release = null;
            clear();
            show(State.IDLE);
        } else {
            fail();
        }
    }

    private void confirmIfVisible() {
        if (activity == null || confirmation == null || activity.isFinishing() || activity.isDestroyed()) return;
        Intent prompt = confirmation;
        confirmation = null;
        try {
            activity.startActivity(prompt);
        } catch (RuntimeException unavailable) {
            AppLog.error("Update confirmation unavailable", unavailable);
            PackageInstaller installer = app.getPackageManager().getPackageInstaller();
            int id = sessionId;
            worker.execute(() -> abandon(installer, id));
            fail();
        }
    }
}
