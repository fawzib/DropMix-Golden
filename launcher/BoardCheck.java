package com.hasbro.dropmix.preservation;

import android.app.Activity;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothGatt;
import android.bluetooth.BluetoothGattCallback;
import android.bluetooth.BluetoothGattCharacteristic;
import android.bluetooth.BluetoothGattService;
import android.bluetooth.BluetoothManager;
import android.bluetooth.BluetoothProfile;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import java.util.UUID;

/** Read the optional inventory service, or request a DG scan without arming a write. */
final class BoardCheck extends BluetoothGattCallback {
    static final UUID GAME = UUID.fromString("0001cfd4-2730-4bb8-b160-502596e4c2fe");
    static final UUID LOADER = UUID.fromString("00001010-d102-11e1-9b23-00025b00a5a5");
    static final String CHANGED = "The board’s Bluetooth services changed. Wait for the game to reconnect.";
    static final UUID SERVICE = UUID.fromString("dfa1e1dc-9d5e-4d97-8461-8d0c00c53410");
    private static final UUID REPORT = UUID.fromString("7a820320-c88e-4776-a290-8d29cc367711");
    private static final String LOST = "Board unavailable. Check the Bluetooth connection.";
    private final Handler main = new Handler(Looper.getMainLooper());
    private final BoardReport report = new BoardReport();
    private final BoardWriter.Screen screen;
    private BluetoothGatt link;
    private BluetoothGattCharacteristic field;
    private Activity activity;
    private BoardWriter probe;
    private boolean discovering, pending, closed;
    private volatile boolean stale;

    BoardCheck(BoardWriter.Screen screen) {
        this.screen = screen;
    }

    static BluetoothDevice connectedBoard(Activity activity) {
        BluetoothManager manager = (BluetoothManager)activity.getSystemService(Context.BLUETOOTH_SERVICE);
        if (manager == null) return null;
        BluetoothDevice target = null;
        for (BluetoothDevice device : manager.getConnectedDevices(BluetoothProfile.GATT)) {
            String name = device.getName();
            if (name == null || !name.matches("(?i)DropMix( [A-Za-z0-9_-]+)?")
                    || name.matches("(?i).* OTA.*")) continue;
            if (target != null) return null;
            target = device;
        }
        return target;
    }

    void start(Activity activity) {
        if (closed || link != null) return;
        this.activity = activity;
        screen.show(BoardWriter.Step.SCAN, "Waiting for a new board scan. Keep the tag in place.", 0);
        if (closed) return;
        try {
            BluetoothDevice target = connectedBoard(activity);
            if (target == null) { finish(false, "Connect exactly one DropMix board in the game first."); return; }
            link = target.connectGatt(activity.getApplicationContext(), false, this);
            if (link == null) { finish(false, LOST); return; }
            main.postDelayed(() -> finish(false, "No fresh board scan. Check the connection and try again."), 10000);
        } catch (SecurityException denied) {
            finish(false, "Bluetooth access is unavailable. Check Android permissions.");
        } catch (RuntimeException error) { finish(false, LOST); }
    }

    private void handle(BluetoothGatt g, Runnable task) {
        main.post(() -> {
            if (closed || link != g) return;
            if (stale) { finish(false, CHANGED); return; }
            try { task.run(); }
            catch (RuntimeException unavailable) { finish(false, LOST); }
        });
    }

    @Override public void onServiceChanged(BluetoothGatt g) {
        stale = true;
        main.post(() -> finish(false, CHANGED));
    }

    @Override public void onConnectionStateChange(BluetoothGatt g, int status, int state) {
        handle(g, () -> {
            if (status != BluetoothGatt.GATT_SUCCESS || state != BluetoothProfile.STATE_CONNECTED) {
                finish(false, LOST);
            } else if (!discovering) {
                discovering = true;
                if (!g.discoverServices()) finish(false, LOST);
            }
        });
    }

    @Override public void onServicesDiscovered(BluetoothGatt g, int status) {
        handle(g, () -> {
            if (!discovering || field != null) return;
            if (status != BluetoothGatt.GATT_SUCCESS || g.getService(GAME) == null
                    || g.getService(LOADER) != null) {
                finish(false, "Couldn’t confirm a normal DropMix connection."); return;
            }
            BluetoothGattService service = g.getService(SERVICE);
            if (service == null && g.getService(BoardWriter.INFO) != null) {
                close();
                probe = new BoardWriter(screen);
                probe.start(activity);
                return;
            }
            field = service == null ? null : service.getCharacteristic(REPORT);
            if (field == null || (field.getProperties() & BluetoothGattCharacteristic.PROPERTY_READ) == 0) {
                finish(false, "This board doesn’t offer NFC reports. Factory PR03 can only report game cards here.");
                return;
            }
            read();
        });
    }

    private void read() {
        if (closed || pending) return;
        if (stale) { finish(false, CHANGED); return; }
        pending = true;
        try {
            if (!link.readCharacteristic(field)) finish(false, LOST);
        } catch (RuntimeException unavailable) { finish(false, LOST); }
    }

    @Override public void onCharacteristicRead(BluetoothGatt g, BluetoothGattCharacteristic c, int status) {
        onCharacteristicRead(g, c, c.getValue(), status);
    }

    @Override public void onCharacteristicRead(BluetoothGatt g, BluetoothGattCharacteristic c,
                                                byte[] value, int status) {
        byte[] copy = value != null && value.length == 14 ? value.clone() : null;
        handle(g, () -> {
            if (!pending || field != c) return;
            pending = false;
            if (status != BluetoothGatt.GATT_SUCCESS) { finish(false, LOST); return; }
            try {
                String text = report.accept(copy);
                if (text == null) main.postDelayed(this::read, 350);
                else finish(true, text + "\n\nDetection alone doesn’t establish playback or writing.");
            } catch (IllegalArgumentException bad) {
                finish(false, "The board sent an invalid or unsupported NFC report.");
            }
        });
    }

    private void finish(boolean ok, String text) {
        if (closed) return;
        close();
        screen.show(ok ? BoardWriter.Step.INFO : BoardWriter.Step.ERROR, text, 0);
    }

    void close() {
        closed = true;
        if (probe != null) probe.close();
        main.removeCallbacksAndMessages(null);
        BluetoothGatt g = link;
        link = null;
        // Release only our client. The game owns the ongoing board session.
        if (g != null) try { g.close(); } catch (RuntimeException ignored) { }
    }
}
