package com.aure.totk.setup;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.os.Handler;
import android.os.IBinder;
import android.os.RemoteException;
import com.aure.totk.GameControlService;
import com.aure.totk.GameSettings;
import com.aure.totk.GameSettingsProtocol;
import java.util.concurrent.Executor;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Visible-menu cache authenticated by one live Binder connection, never by a persisted PID.
 * All state belongs to the menu UI thread; only the bounded Binder transaction runs on a worker. */
final class RunningGameSettings {
    private static final long QUERY_TIMEOUT_MS = 2000;
    private final Context context;
    private final Handler main;
    private final Executor worker;
    private final Runnable changed;
    private ServiceConnection connection;
    private IBinder binder;
    private IBinder.DeathRecipient death;
    private GameSettings.Session session;
    private Runnable timeout;
    private long generation;
    private boolean pending, failed;
    private String reason = "not-connected";

    RunningGameSettings(Context context, Handler main, Runnable changed) {
        this(context, main, Executors.newSingleThreadExecutor(r -> {
            Thread thread = new Thread(r, "game-settings-query"); thread.setDaemon(true); return thread;
        }), changed);
    }
    RunningGameSettings(Context context, Handler main, Executor worker, Runnable changed) {
        this.context = context; this.main = main; this.worker = worker; this.changed = changed;
    }

    /** The caller checks the native game lock before enabling this. Bind races can create an empty process;
     * its service returns no session and can never make an old on-disk record look current. */
    void update(boolean visibleGame) {
        if (!visibleGame) { stop(); return; }
        if (binder != null && !binder.isBinderAlive()) { unavailable("binder-dead"); return; }
        if (connection != null || failed) return;
        pending = true; reason = "query-pending";
        ServiceConnection next = new ServiceConnection() {
            @Override public void onServiceConnected(ComponentName name, IBinder service) {
                if (connection != this) return;
                clearBinder();
                final long request = ++generation;
                binder = service; pending = true; reason = "query-pending";
                death = () -> main.post(() -> {
                    if (connection == this && binder == service && generation == request) unavailable("binder-died");
                });
                try { service.linkToDeath(death, 0); }
                catch (RemoteException dead) { unavailable("binder-dead"); return; }
                armTimeout(this, request);
                worker.execute(() -> {
                    GameSettings.Session value = null;
                    String result = "session-unknown";
                    try {
                        value = GameSettingsProtocol.query(service);
                        if (value != null) result = "session-ready";
                    } catch (RemoteException | RuntimeException unavailable) {
                        result = "query-" + unavailable.getClass().getSimpleName();
                    }
                    final GameSettings.Session reply = value;
                    final String replyReason = result;
                    main.post(() -> {
                        if (connection != this || binder != service || generation != request) return;
                        if (!service.isBinderAlive()) { unavailable("binder-dead"); return; }
                        cancelTimeout();
                        session = reply; pending = false; reason = replyReason;
                        main.post(changed);
                    });
                });
            }
            private void ended(String why) { if (connection == this) unavailable(why); }
            @Override public void onServiceDisconnected(ComponentName name) { ended("disconnected"); }
            @Override public void onBindingDied(ComponentName name) { ended("binding-died"); }
            @Override public void onNullBinding(ComponentName name) { ended("null-binding"); }
        };
        connection = next;
        armTimeout(next, generation);
        try {
            // Ordinary binding only; this query does not opt the game into GameHold or change native pause behavior.
            if (!context.bindService(new Intent(context, GameControlService.class).setAction(GameSettingsProtocol.ACTION),
                    next, Context.BIND_AUTO_CREATE)) unavailable("bind-refused");
        } catch (RuntimeException unavailable) { unavailable("bind-" + unavailable.getClass().getSimpleName()); }
    }

    boolean pending() { return pending; }
    int pid() { return session == null ? 0 : session.pid; }
    String matchReason(String expectedEnv) {
        if (pending) return "query-pending";
        if (session == null || binder == null) return reason;
        if (!binder.isBinderAlive()) { unavailable("binder-dead"); return reason; }
        if (expectedEnv == null) return "selection-missing";
        return session.matches(expectedEnv) ? "match" : "environment-mismatch";
    }

    private void armTimeout(ServiceConnection expected, long request) {
        cancelTimeout();
        timeout = () -> { if (connection == expected && generation == request && pending) unavailable("query-timeout"); };
        main.postDelayed(timeout, QUERY_TIMEOUT_MS);
    }
    private void cancelTimeout() {
        if (timeout != null) main.removeCallbacks(timeout);
        timeout = null;
    }
    private void clearBinder() {
        session = null;
        if (binder != null && death != null) {
            try { binder.unlinkToDeath(death, 0); }
            catch (java.util.NoSuchElementException ignored) { /* Death may already have removed the recipient. */ }
        }
        binder = null; death = null;
    }
    private void release() {
        generation++;
        cancelTimeout();
        clearBinder();
        ServiceConnection old = connection;
        connection = null; pending = false;
        if (old != null) {
            try { context.unbindService(old); }
            catch (IllegalArgumentException ignored) { /* A refused or failed bind may not be registered. */ }
        }
    }
    private void unavailable(String why) {
        release(); failed = true; reason = why;
        main.post(changed);
    }
    /** Stop/recreation invalidates queued replies as well as the active connection. A later visible session re-queries. */
    void stop() { release(); failed = false; reason = "not-connected"; }
    void dispose() {
        stop();
        if (worker instanceof ExecutorService) ((ExecutorService) worker).shutdownNow();
    }
}
