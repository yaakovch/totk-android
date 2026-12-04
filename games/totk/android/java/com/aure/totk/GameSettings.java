package com.aure.totk;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.UUID;

/** The settings actually read by this game process, independent of later menu edits.
 * No Android dependencies. The game exposes its immutable live session through GameSettingsProtocol;
 * persisted records are diagnostic only and are never accepted as proof by the menu. */
public final class GameSettings {
    private static final String VERSION = "totk-game-settings-v1";
    private static final String SNAPSHOT = "game-settings";
    private static boolean captured;
    private static volatile Session active;

    /** A fixed-size digest of the exact UTF-8 environment. The live Binder, not a PID or a disk record,
     * authenticates this process-specific session; an empty service process has no active session. */
    public static final class Session {
        public final int pid;
        public final String id, fingerprint;
        public Session(int pid, String id, String fingerprint) {
            if (pid <= 0 || id == null || id.length() > 96 || !id.startsWith(pid + ":") || !id.matches("[0-9]+:[0-9]+:[0-9a-f-]{36}")
                    || fingerprint == null || !fingerprint.matches("[0-9a-f]{64}"))
                throw new IllegalArgumentException("invalid live game settings identity");
            this.pid = pid; this.id = id; this.fingerprint = fingerprint;
        }
        public boolean matches(String env) { return env != null && fingerprint.equals(fingerprint(env)); }
    }

    /** Read only from the game process. Never restore this value from the persisted snapshot. */
    public static Session current() { return active; }

    private static String fingerprint(String env) {
        try {
            byte[] hash = MessageDigest.getInstance("SHA-256").digest(env.getBytes(StandardCharsets.UTF_8));
            StringBuilder value = new StringBuilder(64);
            for (byte b : hash) value.append(Character.forDigit((b >>> 4) & 15, 16)).append(Character.forDigit(b & 15, 16));
            return value.toString();
        } catch (NoSuchAlgorithmException impossible) { throw new AssertionError(impossible); }
    }

    public static final class Pending {
        private final String record, env;
        private final Session session;
        private Pending(String record, String env, Session session) { this.record = record; this.env = env; this.session = session; }
    }

    /** Capture before NativeActivity synchronously reads settings.env. Activity recreation and resume must not
     * replace the immutable process snapshot with a newer menu selection. Failure remains unknown for this run. */
    public static synchronized Pending capture(File filesDir, int pid) throws IOException {
        if (captured) return null;
        captured = true;
        String env = readEnv(filesDir);
        String start = processStart(pid);
        return new Pending(VERSION + "\n" + pid + "\n" + start + "\n" + env, env,
                new Session(pid, pid + ":" + start + ":" + UUID.randomUUID(), fingerprint(env)));
    }

    /** Publish only after native startup returned. A failed Activity launch never creates a new snapshot. */
    public static void started(File filesDir, Pending pending) throws IOException {
        if (pending == null) return;
        if (!pending.env.equals(readEnv(filesDir))) throw new IOException("settings changed during game startup");
        File state = new File(filesDir, "state");
        if (!state.isDirectory() && !state.mkdirs() && !state.isDirectory()) throw new IOException("cannot create " + state);
        File target = new File(state, SNAPSHOT), temp = new File(state, SNAPSHOT + ".tmp");
        try {
            try (FileOutputStream out = new FileOutputStream(temp)) {
                out.write(pending.record.getBytes(StandardCharsets.UTF_8));
                out.getFD().sync();
            }
            Files.move(temp.toPath(), target.toPath(), StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally { Files.deleteIfExists(temp.toPath()); }
        active = pending.session;
    }

    /** Linux field 22 distinguishes a reused PID from the process that captured the settings. The comm field can
     * contain spaces and parentheses, so split only after its final closing parenthesis. */
    private static String processStart(int pid) throws IOException {
        String stat = new String(Files.readAllBytes(new File("/proc/" + pid + "/stat").toPath()), StandardCharsets.US_ASCII);
        int end = stat.lastIndexOf(')');
        if (end < 0) throw new IOException("missing process identity");
        String[] fields = stat.substring(end + 1).trim().split("\\s+");
        if (fields.length < 20 || !fields[19].matches("[0-9]+")) throw new IOException("invalid process identity");
        return fields[19];
    }

    private static String readEnv(File filesDir) throws IOException {
        return new String(Files.readAllBytes(new File(filesDir, "settings.env").toPath()), StandardCharsets.UTF_8);
    }

    private GameSettings() { }
}
