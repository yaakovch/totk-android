"""Immutable game-process settings capture, using production Java.

Persisted records must never authenticate a live session, even with a matching PID.
Binder transport/lifecycle is covered separately; Android routing still needs device checks.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest
from android_game_settings_fixture import game_settings_sources

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'games/totk/android/java/com/aure/totk'

PROBE = r'''package com.aure.totk.setup;
import com.aure.totk.GameSettings;
import com.aure.totk.GameSettingsHostProc;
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
        GameSettingsHostProc.prepare(dir);
        int pid = (int) ProcessHandle.current().pid();
        File snapshot = new File(dir, "state/game-settings");
        switch (args[0]) {
            case "immutable": {
                write(dir, A);
                check(GameSettings.current() == null, "legacy process guessed active settings");
                GameSettings.Pending pending = GameSettings.capture(dir, pid);
                check(!snapshot.exists() && GameSettings.current() == null, "capture published before native startup");
                GameSettings.started(dir, pending);
                GameSettings.Session live = GameSettings.current();
                check(live != null && live.pid == pid && live.matches(A), "successful start did not publish captured settings");
                check(live.id.startsWith(pid+":"+GameSettingsHostProc.START+":"), "Linux stat start field was misparsed");
                write(dir, B);
                check(GameSettings.capture(dir, pid) == null, "Activity recreation recaptured pending settings");
                GameSettings.started(dir, null);
                check(GameSettings.current() == live && live.matches(A) && !live.matches(B),
                        "later menu edit changed the active snapshot");
                check(live.fingerprint.length() == 64 && !live.fingerprint.contains("TOTK_"), "fingerprint leaks environment contents");
                break;
            }
            case "failed-start": {
                write(dir, A);
                GameSettings.capture(dir, pid); // NativeActivity startup throws/exits: started is never called.
                check(!snapshot.exists() && GameSettings.current() == null, "failed startup looked resumable");
                break;
            }
            case "failed-capture": {
                try { GameSettings.capture(dir, pid); throw new AssertionError("missing env read succeeded"); }
                catch (IOException expected) { }
                write(dir, B);
                check(GameSettings.capture(dir, pid) == null && GameSettings.current() == null,
                        "later Activity guessed the settings that failed to capture at process start");
                break;
            }
            case "stat-missing": case "stat-no-close": case "stat-short": case "stat-nonnumeric": {
                write(dir,A);
                if(args[0].equals("stat-missing")) Files.delete(GameSettingsHostProc.path());
                else Files.writeString(GameSettingsHostProc.path(),
                    args[0].equals("stat-no-close") ? pid+" missing-comm S 0" :
                    args[0].equals("stat-short") ? pid+" (name) S 0" :
                    pid+" (name) S"+" 0".repeat(18)+" invalid 0");
                try { GameSettings.capture(dir,pid); throw new AssertionError("invalid process identity accepted"); }
                catch(IOException expected) {}
                check(GameSettings.current()==null && !snapshot.exists(),"invalid identity published a session");
                GameSettingsHostProc.valid();
                check(GameSettings.capture(dir,pid)==null,"failed capture retried a later identity");
                break;
            }
            case "identity": {
                snapshot.getParentFile().mkdirs();
                Files.writeString(snapshot.toPath(), "totk-game-settings-v1\n" + pid + "\n0\n" + A);
                check(GameSettings.current() == null, "disk snapshot with a reused PID authenticated an empty process");
                write(dir, B); GameSettings.started(dir, GameSettings.capture(dir, pid));
                GameSettings.Session live = GameSettings.current();
                check(live.matches(B) && !live.matches(A), "old persisted settings replaced live settings");
                Files.writeString(snapshot.toPath(), "legacy\n" + pid + "\n" + A);
                check(GameSettings.current() == live && live.matches(B), "disk mutation changed authenticated memory");
                break;
            }
            case "startup-race": {
                write(dir, A); GameSettings.Pending pending = GameSettings.capture(dir, pid);
                write(dir, B);
                try { GameSettings.started(dir, pending); throw new AssertionError("startup race accepted"); }
                catch (IOException expected) { }
                check(!snapshot.exists() && GameSettings.current() == null,
                        "concurrent edit guessed which environment native loaded");
                break;
            }
            case "effective": {
                Settings settings = new Settings(Map.of("frame_gen", "qcom4x"), "QCS8550");
                String env = settings.env("en-US", null);
                write(dir, env); GameSettings.started(dir, GameSettings.capture(dir, pid));
                settings.set("frame_gen_target", "119");
                check(GameSettings.current().matches(settings.env("en-US", null)), "inactive adaptive target demanded restart");
                settings.set("frame_output", "adaptive");
                check(!GameSettings.current().matches(settings.env("en-US", null)), "adaptive profile reused 30 fps source runtime");
                settings.set("frame_output", "qcom4x");
                check(GameSettings.current().matches(settings.env("en-US", null)), "reverting effective settings still demanded restart");
                check(!GameSettings.current().matches(settings.env("ja-JP", null)), "language change falsely claimed active");
                settings.set("lsfg_quality", "quality");
                check(GameSettings.current().matches(settings.env("en-US", null)), "inactive engine tuning demanded restart");
                settings.set("frame_gen_engine", "lsfg");
                check(!GameSettings.current().matches(settings.env("en-US", null)), "new engine falsely claimed active");
                settings.set("frame_gen_engine", "qcom");
                check(GameSettings.current().matches(settings.env("en-US", null)), "reverting engine falsely demanded restart");
                break;
            }
            case "model-effective": {
                Settings settings = new Settings(Map.of("frame_gen", "adaptive", "frame_gen_engine", "lsfg"), "QCS8550");
                write(dir, settings.env("en-US", null)); GameSettings.started(dir, GameSettings.capture(dir, pid));
                settings.set("mako_flow", "0.25");
                check(GameSettings.current().matches(settings.env("en-US", null)), "inactive MAKO tuning demanded restart");
                settings.set("lsfg_flow", "0.25");
                check(!GameSettings.current().matches(settings.env("en-US", null)), "flow change falsely claimed active");
                settings.set("lsfg_flow", "0.5"); settings.set("lsfg_precision", "fp32");
                check(!GameSettings.current().matches(settings.env("en-US", null)), "precision change falsely claimed active");
                settings.set("lsfg_precision", "auto"); settings.set("lsfg_quality", "quality");
                check(!GameSettings.current().matches(settings.env("en-US", null)), "model change falsely claimed active");
                settings.set("lsfg_quality", "performance");
                check(GameSettings.current().matches(settings.env("en-US", null)), "restoring model tuning demanded restart");
                settings.set("frame_gen_engine", "mako");
                check(!GameSettings.current().matches(settings.env("en-US", null)), "MAKO reused LSFG session");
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
                check(gamePid != pid && snapshot.exists() && GameSettings.current() == null,
                        "another process restored a live session from the game JVM's persisted snapshot");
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
        cls.command([javac, '--release', '17', '-d', cls.classes, probe,
                     *game_settings_sources(JAVA, cls.work), JAVA / 'setup/Settings.java'])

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

    def test_missing_or_malformed_proc_identity_cannot_publish_a_session(self):
        for mode in ('stat-missing', 'stat-no-close', 'stat-short', 'stat-nonnumeric'):
            with self.subTest(mode=mode):
                self.probe(mode)

    def test_effective_profile_changes_require_restart_but_inactive_choices_do_not(self):
        self.probe('effective')
        self.probe('model-effective')

    def test_another_process_cannot_restore_a_session_from_the_shared_snapshot(self):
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
        store = (JAVA / 'setup/SettingsStore.java').read_text()
        self.assertNotIn('/proc/', store)
        self.assertNotIn('GameSettings.matchReason', store)
        self.assertIn('running.matchReason(', store)
