package com.hasbro.dropmix.preservation;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Environment;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import android.system.StructStat;
import java.io.*;

/** Keep Unity's PlayerPrefs, setup and the thumbnail reader on the same volume. */
final class CardStorage {
    private static final String UNITY_SD = "use_external_storage_for_card_cache";
    private static final String ACTIVE = "cardVolume", REQUEST = "nextCardVolume", CLEAN = "cleanCardPair";
    private static final String LAST_SD = "lastCardSD";
    private static final String PHONE = "device", LEGACY_SD = "removable";
    private final SharedPreferences setup, unity;
    private final Library.Stat stat;

    CardStorage(Context context) {
        this(context.getSharedPreferences("dropmix_setup", Context.MODE_PRIVATE),
                context.getSharedPreferences(context.getPackageName() + ".v2.playerprefs", Context.MODE_PRIVATE),
                CardStorage::modified);
    }

    CardStorage(SharedPreferences setup, SharedPreferences unity, Library.Stat stat) {
        this.setup = setup;
        this.unity = unity;
        this.stat = stat;
    }

    static long modified(File file, int size) throws IOException {
        try {
            StructStat info = Os.lstat(file.getPath());
            if (!OsConstants.S_ISREG(info.st_mode)) throw new IOException("Unexpected file at " + file.getName());
            // st_mtime has second precision. Round up so a file modified in
            // the same second as the marker still gets its CRC checked.
            return info.st_size == size ? (info.st_mtime + 1) * 1000 : -1;
        } catch (ErrnoException failure) {
            if (failure.errno == OsConstants.ENOENT) return -1;
            throw new IOException("Cannot check " + file.getName(), failure);
        }
    }

    // At boot, a directory name can exist before Android has mounted the
    // actual device storage containing the expansion and player saves.
    static File primary(Context context) {
        try {
            return Environment.MEDIA_MOUNTED.equals(Environment.getExternalStorageState())
                    ? context.getExternalFilesDir(null) : null;
        } catch (RuntimeException unavailable) { return null; }
    }

    // Match DropmixActivity.FindExternalStoragePath, including the ordering
    // when more than one removable device is present.
    static File removable(Context context) {
        File[] dirs;
        try { dirs = context.getExternalFilesDirs(null); }
        catch (RuntimeException unavailable) { return null; }
        if (dirs != null) for (File dir : dirs) {
            if (dir == null) continue;
            try {
                if (Environment.isExternalStorageRemovable(dir)
                        && Environment.MEDIA_MOUNTED.equals(Environment.getExternalStorageState(dir)))
                    return dir;
            } catch (RuntimeException unavailable) { /* try the next volume */ }
        }
        return null;
    }

    private String active() {
        if (setup.contains(ACTIVE)) return setup.getString(ACTIVE, PHONE);
        return unity.getInt(UNITY_SD, 0) == 1 ? LEGACY_SD : PHONE;
    }

    private String desired() { return setup.getString(REQUEST, active()); }
    boolean wantsSD() { return !PHONE.equals(desired()); }
    boolean readyForResume(Plan plan) {
        return !setup.contains(REQUEST) && plan.external == (unity.getInt(UNITY_SD, 0) == 1);
    }
    boolean differentCard(File sd) {
        String target = desired();
        return sd != null && !PHONE.equals(target) && !LEGACY_SD.equals(target)
                && !sd.getAbsolutePath().equals(target);
    }

    // Only the switch request is written while Unity is running. Its shutdown
    // can still flush the old PlayerPrefs. Setup commits the switch on restart.
    void request(File sd) throws IOException {
        String next = sd == null ? PHONE : sd.getAbsolutePath();
        // A cancelled switch can leave a partial copy on the other volume.
        SharedPreferences.Editor edit = setup.edit().putString(REQUEST, next).remove(CLEAN);
        if (sd != null) edit.putString(LAST_SD, next);
        if (!edit.commit())
            throw new IOException("Could not save the storage choice.");
    }

    static final class Plan {
        final File primary, sd, root, other;
        final String volume, pair;
        final boolean external, migrate;

        Plan(File primary, File sd, boolean external, boolean switching, String cleaned) {
            this.primary = primary;
            this.sd = sd;
            this.external = external;
            volume = external ? sd.getAbsolutePath() : PHONE;
            root = new File(external ? sd : primary, "CardAssets");
            pair = sd == null ? null : volume + "\n" + primary + "\n" + sd + "\n" + BuildConfig.PACK_HASH;
            File previous = sd == null ? null : new File(external ? primary : sd, "CardAssets");
            other = previous != null && !previous.equals(root) && !pair.equals(cleaned)
                    && previous.isDirectory() ? previous : null;
            migrate = switching || other != null;
        }

        void check(File currentPrimary, File currentSD) throws IOException {
            if (!primary.equals(currentPrimary))
                throw new IOException("Device storage changed. Check storage and try again.");
            if (external && !sd.equals(currentSD))
                throw new IOException("Reinsert the selected SD card and try again.");
        }
    }

    Plan plan(File primary, File sd) throws IOException {
        if (primary == null) throw new IOException("Device storage is unavailable.");
        String target = desired();
        boolean external = !PHONE.equals(target);
        if (external) {
            if (sd == null)
                throw new IOException("The SD card is missing or read-only. Reinsert it and try again.");
            if (differentCard(sd))
                throw new IOException("A different SD card is mounted. Reinsert the selected card.");
            // Pin the first legacy selection before any writes, even if interrupted.
            if (LEGACY_SD.equals(target)) request(sd);
        } else if (sd != null && !sd.getAbsolutePath().equals(setup.getString(LAST_SD, sd.getAbsolutePath()))) {
            // A switch to the phone with the selected card absent does not
            // authorize cleanup on an unrelated card in the same slot.
            sd = null;
        }
        return new Plan(primary, sd, external, setup.contains(REQUEST) || (external && !setup.contains(ACTIVE)),
                setup.getString(CLEAN, ""));
    }

    interface Volumes {
        File primary();
        File sd();
    }

    // No source cleanup until the destination, both preferences and the full
    // pack have committed. A failure leaves the request available for retry.
    int install(Plan plan, Volumes volumes, InputStream pack, File obb, File privateDir,
                Library.Listener listener) throws IOException {
        plan.check(volumes.primary(), volumes.sd());
        Library library = new Library(stat);
        Library.Mode mode = plan.migrate ? Library.Mode.MIGRATE
                : setup.contains(ACTIVE) ? Library.Mode.LAUNCH : Library.Mode.UPGRADE;
        int restored = library.install(pack, obb, plan.root, privateDir, BuildConfig.PACK_HASH, mode, listener);
        if (restored < 0 || listener.cancelled()) return -1;
        plan.check(volumes.primary(), volumes.sd());
        if (!desired().equals(plan.volume)) throw new IOException("Storage selection changed.");
        if (!setup.contains(ACTIVE) || !readyForResume(plan)) {
            if (!unity.edit().putInt(UNITY_SD, plan.external ? 1 : 0).commit()
                    || !setup.edit().putString(ACTIVE, plan.volume).remove(REQUEST).commit())
                throw new IOException("Could not save the storage choice. Free device space and retry.");
        }

        if (plan.pair != null && !plan.pair.equals(setup.getString(CLEAN, ""))
                && plan.sd.equals(volumes.sd())) {
            try {
                if (plan.other != null) {
                    int removed = library.removeDuplicates(plan.other, listener);
                    if (removed < 0) return -1;
                    listener.cleaned(removed);
                }
                if (plan.sd.equals(volumes.sd()) && !listener.cancelled()
                        && !setup.edit().putString(CLEAN, plan.pair).commit())
                    throw new IOException("Could not record duplicate cleanup.");
            } catch (IOException | SecurityException failure) {
                // A read-only or ejected source must never prevent a verified
                // destination from starting. Retry cleanup on the next launch.
                listener.cleanupFailed(failure);
            }
        }
        plan.check(volumes.primary(), volumes.sd());
        return listener.cancelled() ? -1 : restored;
    }
}
