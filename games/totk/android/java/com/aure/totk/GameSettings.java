package com.aure.totk;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.StandardCopyOption;

/** The settings actually read by this game process, independent of later menu edits.
 * No Android dependencies: the process-start capture and persisted comparison are host-tested. */
public final class GameSettings {
    private static final String VERSION = "totk-game-settings-v1";
    private static final String SNAPSHOT = "game-settings";
    private static boolean captured;

    public static final class Pending {
        private final String record, env;
        private Pending(String record, String env) { this.record = record; this.env = env; }
    }

    /** Capture before NativeActivity synchronously reads settings.env. Activity recreation and resume must not
     * replace the immutable process snapshot with a newer menu selection. Failure remains unknown for this run. */
    public static synchronized Pending capture(File filesDir, int pid) throws IOException {
        if (captured) return null;
        captured = true;
        String env = readEnv(filesDir);
        return new Pending(VERSION + "\n" + pid + "\n" + processStart(pid) + "\n" + env, env);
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
    }

    /** Called only while the authoritative native game lock says GAME. A missing, legacy, unreadable or stale
     * snapshot requires a restart; the setup process cannot claim that newly written settings are already active. */
    public static boolean matches(File filesDir, int pid, String expectedEnv) {
        return matchReason(filesDir, pid, expectedEnv).equals("match");
    }

    /** Bounded callers may log this result. It contains identities/lengths only, never environment contents. */
    public static String matchReason(File filesDir, int pid, String expectedEnv) {
        if (pid <= 0) return "process-missing";
        if (expectedEnv == null) return "selection-missing";
        String record;
        try {
            record = new String(Files.readAllBytes(new File(filesDir, "state/" + SNAPSHOT).toPath()), StandardCharsets.UTF_8);
        } catch (NoSuchFileException missing) { return "snapshot-missing"; }
        catch (IOException | SecurityException unavailable) { return "snapshot-read-" + unavailable.getClass().getSimpleName(); }
        String[] lines = record.split("\n", 4);
        if (lines.length != 4 || !lines[0].equals(VERSION) || !lines[1].matches("[0-9]+")
                || !lines[2].matches("[0-9]+")) return "snapshot-invalid";
        if (!lines[1].equals(String.valueOf(pid))) return "pid-mismatch recorded=" + lines[1];
        String start;
        try { start = processStart(pid); }
        catch (IOException | SecurityException unavailable) { return "identity-read-" + unavailable.getClass().getSimpleName(); }
        if (!start.equals(lines[2])) return "identity-mismatch";
        return expectedEnv.equals(lines[3]) ? "match" : "environment-mismatch selected-bytes="
                + expectedEnv.getBytes(StandardCharsets.UTF_8).length + " recorded-bytes="
                + lines[3].getBytes(StandardCharsets.UTF_8).length;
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
