"""Live-game settings identity and immutable startup capture, using production Java.

The separate JVM check models the setup/game process boundary. Android task routing
and the actual native lock remain device acceptance checks.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'games/totk/android/java/com/aure/totk'

PROBE = r'''package com.aure.totk.setup;
import com.aure.totk.GameSettings;
import java.io.*;
import java.nio.file.*;
import java.util.*;
public final class GameSettingsProbe {
    static final String A = "TOTK_FRAMEGEN_MODE=qcom\nTOTK_FPS_OUTPUT_HZ=120\nTOTK_FPS_REAL_CAP=30\n";
    static final String B = "TOTK_FRAMEGEN_MODE=qcom\nTOTK_FPS_OUTPUT_HZ=120\nTOTK_FPS_REAL_CAP=60\n";
    static void check(boolean value, String why) { if (!value) throw new AssertionError(why); }
    static void write(File dir, String env) throws IOException { Files.writeString(new File(dir, "settings.env").toPath(), env); }
    public static void main(String[] args) throws Exception {
        File dir = new File(args[1]); dir.mkdirs();
        int pid = (int) ProcessHandle.current().pid();
        File snapshot = new File(dir, "state/game-settings");
        switch (args[0]) {
            case "immutable": {
                write(dir, A);
                check(!GameSettings.matches(dir, pid, A), "legacy process guessed active settings");
                check(GameSettings.matchReason(dir, pid, A).equals("snapshot-missing"), "missing snapshot reason lost");
                GameSettings.Pending pending = GameSettings.capture(dir, pid);
                check(!snapshot.exists(), "capture published before native startup");
                GameSettings.started(dir, pending);
                check(GameSettings.matches(dir, pid, A), "successful start did not publish captured settings");
                write(dir, B);
                check(GameSettings.capture(dir, pid) == null, "Activity recreation recaptured pending settings");
                GameSettings.started(dir, null);
                check(GameSettings.matches(dir, pid, A) && !GameSettings.matches(dir, pid, B),
                        "later menu edit changed the active snapshot");
                String reason = GameSettings.matchReason(dir, pid, B);
                check(reason.startsWith("environment-mismatch ") && !reason.contains("TOTK_"), "diagnostic leaks environment contents");
                break;
            }
            case "failed-start": {
                write(dir, A);
                GameSettings.capture(dir, pid); // NativeActivity startup throws/exits: started is never called.
                check(!snapshot.exists() && !GameSettings.matches(dir, pid, A), "failed startup looked resumable");
                break;
            }
            case "failed-capture": {
                try { GameSettings.capture(dir, pid); throw new AssertionError("missing env read succeeded"); }
                catch (IOException expected) { }
                write(dir, B);
                check(GameSettings.capture(dir, pid) == null && !GameSettings.matches(dir, pid, B),
                        "later Activity guessed the settings that failed to capture at process start");
                break;
            }
            case "identity": {
                write(dir, A); GameSettings.started(dir, GameSettings.capture(dir, pid));
                check(!GameSettings.matches(dir, Integer.MAX_VALUE, A) && !GameSettings.matches(dir, 0, A), "stale PID accepted");
                check(GameSettings.matchReason(dir, Integer.MAX_VALUE, A).startsWith("pid-mismatch recorded="), "PID reason lost");
                String record = Files.readString(snapshot.toPath());
                String[] lines = record.split("\\n", 4);
                Files.writeString(snapshot.toPath(), lines[0] + "\n" + lines[1] + "\n0\n" + lines[3]);
                check(!GameSettings.matches(dir, pid, A), "reused PID with another start identity accepted");
                check(GameSettings.matchReason(dir, pid, A).equals("identity-mismatch"), "start identity reason lost");
                Files.writeString(snapshot.toPath(), "legacy\n" + pid + "\n" + A);
                check(!GameSettings.matches(dir, pid, A), "unrecognized snapshot accepted");
                break;
            }
            case "startup-race": {
                write(dir, A); GameSettings.Pending pending = GameSettings.capture(dir, pid);
                write(dir, B);
                try { GameSettings.started(dir, pending); throw new AssertionError("startup race accepted"); }
                catch (IOException expected) { }
                check(!snapshot.exists() && !GameSettings.matches(dir, pid, A) && !GameSettings.matches(dir, pid, B),
                        "concurrent edit guessed which environment native loaded");
                break;
            }
            case "effective": {
                Settings settings = new Settings(Map.of("frame_gen", "qcom4x"), "QCS8550");
                String env = settings.env("en-US", null);
                write(dir, env); GameSettings.started(dir, GameSettings.capture(dir, pid));
                settings.set("frame_gen_target", "119");
                check(GameSettings.matches(dir, pid, settings.env("en-US", null)), "inactive adaptive target demanded restart");
                settings.set("frame_output", "adaptive");
                check(!GameSettings.matches(dir, pid, settings.env("en-US", null)), "adaptive profile reused 30 fps source runtime");
                settings.set("frame_output", "qcom4x");
                check(GameSettings.matches(dir, pid, settings.env("en-US", null)), "reverting effective settings still demanded restart");
                check(!GameSettings.matches(dir, pid, settings.env("ja-JP", null)), "language change falsely claimed active");
                break;
            }
            case "server": {
                write(dir, A); GameSettings.started(dir, GameSettings.capture(dir, pid));
                System.out.println(pid); System.out.flush();
                System.in.read();
                return;
            }
            case "client": {
                int gamePid = Integer.parseInt(args[2]);
                check(gamePid != pid && GameSettings.matches(dir, gamePid, A) && !GameSettings.matches(dir, gamePid, B),
                        "setup JVM could not identify immutable settings from the live game JVM");
                break;
            }
            default: throw new AssertionError("unknown mode");
        }
        System.out.println("passed " + args[0]);
    }
}
'''


class GameSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.java, javac = shutil.which('java'), shutil.which('javac')
        if not cls.java or not javac:
            raise unittest.SkipTest('host JDK required')
        scratch = Path(os.environ.get('TOTK_SETUP_WORK', ROOT / '.scratch/setup-tests')).resolve() / 'game-settings'
        scratch.mkdir(parents=True, exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(prefix='settings-', dir=scratch)
        cls.addClassCleanup(cls.temp.cleanup)
        cls.work = Path(cls.temp.name)
        probe = cls.work / 'GameSettingsProbe.java'
        probe.write_text(PROBE)
        cls.classes = cls.work / 'classes'
        cls.command([javac, '--release', '17', '-d', cls.classes, probe, JAVA / 'GameSettings.java', JAVA / 'setup/Settings.java'])

    @staticmethod
    def command(args):
        result = subprocess.run(list(map(str, args)), text=True, capture_output=True, timeout=30)
        if result.returncode:
            raise AssertionError(f'{args}\n{result.stdout}\n{result.stderr}')
        return result

    def java_args(self, mode, case, *extra):
        return list(map(str, [self.java, '-cp', self.classes, 'com.aure.totk.setup.GameSettingsProbe', mode, case, *extra]))

    def probe(self, mode):
        case = tempfile.mkdtemp(prefix='case-', dir=self.work)
        self.assertIn('passed ' + mode, self.command(self.java_args(mode, case)).stdout)

    def test_new_process_snapshot_survives_resume_and_activity_recreation(self):
        self.probe('immutable')

    def test_failed_or_unknown_startup_cannot_claim_active_settings(self):
        for mode in ('failed-start', 'failed-capture', 'startup-race'):
            with self.subTest(mode=mode):
                self.probe(mode)

    def test_stale_process_and_unrecognized_snapshot_require_restart(self):
        self.probe('identity')

    def test_effective_profile_changes_require_restart_but_inactive_choices_do_not(self):
        self.probe('effective')

    def test_setup_process_compares_against_live_game_process(self):
        case = tempfile.mkdtemp(prefix='case-', dir=self.work)
        game = subprocess.Popen(self.java_args('server', case), text=True, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            pid = game.stdout.readline().strip()
            self.assertTrue(pid.isdigit(), 'game JVM did not publish its snapshot')
            self.assertIn('passed client', self.command(self.java_args('client', case, pid)).stdout)
        finally:
            game.communicate('\n', timeout=10)
        self.assertEqual(game.returncode, 0)

    def test_startup_wiring_captures_before_native_and_publishes_after_success(self):
        activity = (JAVA / 'TotkActivity.java').read_text()
        create = activity.split('@Override protected void onCreate(Bundle state)', 1)[1].split('private void displaySleepChanged', 1)[0]
        self.assertLess(create.index('GameSettings.capture('), create.index('super.onCreate(state);'))
        self.assertLess(create.index('super.onCreate(state);'), create.index('GameSettings.started('))
        menu = (JAVA / 'setup/SetupActivity.java').read_text()
        launch = menu.split('private void launchGame(boolean anyway)', 1)[1].split('private void startGame()', 1)[0]
        self.assertLess(launch.index('routeRunningGame(anyway)'), launch.index('GameLock.start('))
        self.assertNotIn('GameSettings.started(', menu)
