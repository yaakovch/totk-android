package com.aure.totk.setup;

import android.content.Context;
import android.content.SharedPreferences;
import android.app.ActivityManager;
import android.os.Build;
import android.os.LocaleList;
import android.util.Log;
import com.aure.totk.companion.DisplayClass;
import com.aure.totk.companion.PresentationController;
import com.aure.totk.GameSettings;
import java.io.IOException;
import java.util.Map;

/** Menu settings in SharedPreferences, mirrored to <private>/settings.env (= ANativeActivity.internalDataPath) for
 * the game process, which parses it in start_game before <game>/totk.env. */
final class SettingsStore {
    private SettingsStore() { }
    static final String ENV = "settings.env";
    private static final String PREFS = "settings", SKIP_MENU = "skip_menu", INITIALIZED = "initialized";
    private static String lastMatchDiagnostic = "";
    private static int matchDiagnostics;

    static SharedPreferences prefs(Context context) { return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE); }
    static String soc() { return Build.SOC_MODEL; }

    /** The stored settings; the first launch stores the profile for this chip (Settings.profile). */
    static Settings load(Context context) {
        SharedPreferences prefs = prefs(context);
        if (!prefs.getBoolean(INITIALIZED, false)) {
            Settings first = Settings.firstRun(soc());
            save(context, first);
            return first;
        }
        return new Settings(prefs.getAll(), soc());
    }
    /** Store every value and rewrite settings.env (on every change, so a game started any other way sees it too). */
    static void save(Context context, Settings settings) {
        SharedPreferences.Editor edit = prefs(context).edit();
        for (Map.Entry<String, String> e : settings.values().entrySet()) edit.putString(e.getKey(), e.getValue());
        edit.putBoolean(INITIALIZED, true).apply();
        writeEnv(context, settings);
    }
    static boolean skipMenu(Context context) { return prefs(context).getBoolean(SKIP_MENU, false); }
    static void skipMenu(Context context, boolean skip) { prefs(context).edit().putBoolean(SKIP_MENU, skip).apply(); }

    static String locale() {
        LocaleList list = LocaleList.getDefault();
        return list.isEmpty() ? null : list.get(0).toLanguageTag();
    }
    /** Rewrite settings.env (atomic, Settings.writeAtomic). Returns null on success, else why it failed. */
    static String writeEnv(Context context, Settings settings) {
        try {
            Settings.writeAtomic(context.getFilesDir(), ENV, settings.env(locale(), StorageLocation.envValue(context)));
            return null;
        } catch (IOException | SecurityException failed) {
            Log.w("TotkMenu", "settings.env not written", failed);
            String why = failed.getMessage();
            return why == null || why.isEmpty() ? failed.getClass().getSimpleName() : why;
        }
    }

    /** Compare effective output, not raw preferences (inactive choices may be retained without changing the game).
     * The native lock is checked by the caller; an empty/cached process alone never implies a resumable game. */
    static boolean matchesRunning(Context context, Settings settings) {
        ActivityManager manager = (ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE);
        java.util.List<ActivityManager.RunningAppProcessInfo> running = manager == null ? null : manager.getRunningAppProcesses();
        int pid = 0;
        if (running != null) for (ActivityManager.RunningAppProcessInfo process : running)
            if (context.getPackageName().equals(process.processName)) { pid = process.pid; break; }
        String reason = GameSettings.matchReason(context.getFilesDir(), pid,
                settings.env(locale(), StorageLocation.envValue(context)));
        String diagnostic = "game-settings game-pid=" + pid + " reason=" + reason;
        if (!diagnostic.equals(lastMatchDiagnostic) && matchDiagnostics < 12) {
            lastMatchDiagnostic = diagnostic;
            matchDiagnostics++;
            Log.w("TotkSetup", diagnostic + " sample=" + matchDiagnostics + "/12 (no environment contents)");
        }
        return reason.equals("match");
    }

    /** The second panel relative to the main display, even when this menu was opened on the second one. */
    static int secondScreen(Context context) { return PresentationController.deviceSecondScreen(context); }
    /** A built-in second panel the companion uses (external, cast and overlay displays are ignored). */
    static boolean secondaryDisplay(Context context) { return secondScreen(context) == DisplayClass.BUILT_IN; }
}
