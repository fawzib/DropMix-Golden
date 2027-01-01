package com.hasbro.dropmix.preservation;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.concurrent.Executor;

// One instance per opt-in. Retired instances reject queued work, even after re-enabling.
final class AppLog implements Thread.UncaughtExceptionHandler {
    private static final int HALF = 5_000_000;
    private final File current, previous;
    private Thread.UncaughtExceptionHandler fallback;
    static volatile AppLog session;
    private final Executor worker;
    private final long run = System.currentTimeMillis(), start = System.nanoTime();
    private final ArrayDeque<byte[]> pending = new ArrayDeque<>();
    private boolean active = true;
    private long sequence;

    AppLog(File directory, Executor worker) {
        // Keep both filenames across upgrades so opt-out also deletes the original writer logs.
        current = new File(directory, "clone.log");
        previous = new File(directory, "clone.previous.log");
        this.worker = worker;
    }

    void start() {
        fallback = Thread.getDefaultUncaughtExceptionHandler();
        if (fallback != null) Thread.setDefaultUncaughtExceptionHandler(this);
        session = this;
    }

    static void info(String event) {
        AppLog log = session;
        if (log != null) log.record(event);
    }

    static void error(String event, Throwable cause) {
        AppLog log = session;
        if (log != null) log.record("ERROR " + event + detail(cause));
    }

    // Exception messages can include private paths, URLs or tag data.
    private static String detail(Throwable cause) {
        StackTraceElement[] trace = cause.getStackTrace();
        return " " + cause.getClass().getName() + (trace.length == 0 ? "" : " at " + trace[0]);
    }

    @Override public void uncaughtException(Thread thread, Throwable cause) {
        // The worker may never run again. Always pass control back to Android or Unity.
        try {
            enqueue("FATAL" + detail(cause), true);
        } finally {
            fallback.uncaughtException(thread, cause);
        }
    }

    void record(String event) {
        enqueue(event, false);
    }

    private void enqueue(String event, boolean fatal) {
        // Stamp callbacks and taps together before scheduling disk work. The wall clock can change.
        synchronized (pending) {
            if (!active) return;
            long ms = (System.nanoTime() - start) / 1_000_000;
            String line = System.currentTimeMillis() + " run=" + run + " #" + (++sequence)
                    + " +" + ms + "ms " + event + "\n";
            pending.add(line.getBytes(StandardCharsets.UTF_8));
            if (!fatal && pending.size() > 1) return;
        }
        // Include earlier events still waiting behind artwork decoding if the process crashes.
        if (fatal) drain();
        else worker.execute(this::drain);
    }

    private synchronized void drain() {
        for (;;) {
            byte[] line;
            synchronized (pending) { line = pending.poll(); }
            if (line == null) return;
            append(line);
        }
    }

    private void append(byte[] line) {
        if (line.length > HALF) return;
        try {
            // Rotate before appending so the two files together never exceed 10 MB.
            if (current.length() + line.length > HALF) {
                if (previous.exists() && !previous.delete()) return;
                if (!current.renameTo(previous)) return;
            }
            try (FileOutputStream out = new FileOutputStream(current, true)) {
                out.write(line);
            }
        } catch (IOException | SecurityException unavailable) {
            // Storage failures must never change a radio transaction.
        }
    }

    boolean clear() {
        synchronized (pending) {
            active = false;
            pending.clear();
        }
        if (session == this) session = null;
        if (Thread.getDefaultUncaughtExceptionHandler() == this)
            Thread.setDefaultUncaughtExceptionHandler(fallback);
        // Wait only for an in-flight append. No retired worker can recreate either file.
        synchronized (this) { return remove(current) & remove(previous); }
    }

    private static boolean remove(File file) {
        try { return file.delete() || !file.exists(); }
        catch (SecurityException unavailable) { return false; }
    }
}
