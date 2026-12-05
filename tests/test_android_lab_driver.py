"""Opt-in allocator diagnostic: production parsers, selector and paired override.

Host checks establish configuration/rollback only, never Turnip execution or
device stability. The real APK and matched Thor run remain separate evidence.
"""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from tests.test_framegen_adaptive_desired import production_function

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / 'games/totk/runtime/frontend_android.c'
PROFILE = {
    'TOTK_FRAMEGEN': 'adaptive',
    'TOTK_FRAMEGEN_ENGINE': 'qcom',
    'TOTK_FG_ADAPTIVE_SLOTS': '0',
    'TOTK_FG_OUTPUT_HZ': '120',
}


class AndroidLabDriver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            raise unittest.SkipTest('A native C compiler is required')
        cls.temp = tempfile.TemporaryDirectory(prefix='lab-driver-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        frontend = FRONTEND.read_text()
        parsers = frontend[frontend.index('static const char *const settings_keys[]'):
                           frontend.index('static void env_default(')]
        helpers = '\n'.join(production_function(frontend, name) for name in (
            'android_lab_noslabcs_diagnostic', 'android_lab_noslabcs_report'))
        source = cls.directory / 'probe.c'
        source.write_text('''#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "framegen_output_timeline.h"
''' + parsers + r'''
static int calls,fail_at;
static int test_setenv(const char *name,const char *value,int overwrite) {
    assert(!overwrite); calls++;
    if(calls==fail_at) { errno=ENOMEM; return -1; }
    return setenv(name,value,overwrite);
}
#define setenv test_setenv
''' + helpers + r'''
#undef setenv
int main(int argc,char **argv) {
    assert(argc==4);
    settings_file(argv[1]); env_file(argv[2]); fail_at=atoi(argv[3]);
    int arm=android_lab_noslabcs_diagnostic();
    /* The production call-site assertion below establishes mirror ordering. */
    fputs("[fixture-mirror-start]\n",stderr);
    android_lab_noslabcs_report(arm);
    const char *debug=getenv("TU_DEBUG"), *lead=getenv("TOTK_FRAMEGEN_LEAD_REFRESHES");
    printf("%s\n%s\n%d\n%d\n",debug ? debug:"<unset>",lead ? lead:"<unset>",arm,calls);
    return 0;
}
''')
        cls.probes = {}
        for flag in (None, '0', '1', '2'):
            binary = cls.directory / ('probe-' + str(flag))
            command = [*compiler, '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror',
                       '-Wno-unused-function', '-I', str(ROOT / 'games/totk/android/gfx'),
                       str(source), '-o', str(binary)]
            if flag is not None:
                command.insert(len(compiler), '-DTOTK_FG_LAB_DIAG_NOSLABCS=' + flag)
            result = subprocess.run(command, capture_output=True, text=True, timeout=30)
            if result.returncode:
                raise AssertionError(result.stdout + result.stderr)
            cls.probes[flag] = binary

    def run_probe(self, *, flag='1', profile=None, inherited=None, developer='', fail_at=0):
        with tempfile.TemporaryDirectory(dir=self.directory) as temporary:
            directory = Path(temporary)
            menu, dev = directory / 'settings.env', directory / 'totk.env'
            menu.write_text(''.join(f'{key}={value}\n' for key, value in
                                    (PROFILE if profile is None else profile).items()))
            dev.write_text(developer)
            original = dev.read_bytes()
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith(('TOTK_', 'DM_')) and key != 'TU_DEBUG'}
            env.update(inherited or {})
            result = subprocess.run([str(self.probes[flag]), str(menu), str(dev), str(fail_at)],
                                    env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(dev.read_bytes(), original)
            debug, lead, arm, calls = result.stdout.splitlines()
            return (debug, lead, int(arm), int(calls)), result.stderr

    def test_only_exact_build_opt_in_applies(self):
        for flag in (None, '0', '2'):
            with self.subTest(flag=flag):
                observed, log = self.run_probe(flag=flag,
                    inherited={'TOTK_FG_LAB_DIAG_NOSLABCS': '1'})
                self.assertEqual(observed, ('<unset>', '<unset>', 0, 0))
                self.assertNotIn('[totk-lab-diagnostic]', log)
        observed, log = self.run_probe()
        self.assertEqual(observed, ('noslabcs', '1', 1, 2))
        self.assertIn('arm=noslabcs-lead1 TOTK_FG_LAB_DIAG_NOSLABCS=1', log)
        self.assertIn('effective TU_DEBUG=noslabcs TOTK_FRAMEGEN_LEAD_REFRESHES=1', log)
        self.assertLess(log.index('[fixture-mirror-start]'), log.index('[totk-lab-diagnostic]'))

    def test_all_valid_output_targets_and_only_selected_profiles(self):
        for target in ('30', '60', '77', '90', '120'):
            observed, _ = self.run_probe(profile={**PROFILE, 'TOTK_FG_OUTPUT_HZ': target})
            self.assertEqual(observed, ('noslabcs', '1', 1, 2))
        for key, value in (('TOTK_FRAMEGEN', 'off'), ('TOTK_FRAMEGEN', 'locked'),
                           ('TOTK_FRAMEGEN_ENGINE', 'lsfg'), ('TOTK_FRAMEGEN_ENGINE', 'mako'),
                           ('TOTK_FG_ADAPTIVE_SLOTS', '1'),
                           ('TOTK_FG_ADAPTIVE_SLOTS', 'invalid'), ('TOTK_FG_OUTPUT_HZ', '0120'),
                           ('TOTK_FG_OUTPUT_HZ', '121'), ('TOTK_FG_OUTPUT_HZ', '')):
            with self.subTest(key=key, value=value):
                observed, log = self.run_probe(profile={**PROFILE, key: value})
                self.assertEqual(observed, ('<unset>', '<unset>', 0, 0))
                self.assertNotIn('[totk-lab-diagnostic]', log)
        observed, _ = self.run_probe(profile={})
        self.assertEqual(observed, ('<unset>', '<unset>', 0, 0))

    def test_any_explicit_value_preserves_both_environment_variables(self):
        for key in ('TU_DEBUG', 'TOTK_FRAMEGEN_LEAD_REFRESHES'):
            for value in ('', '0', '1', '2', 'invalid', 'noslabcs', 'sysmem,flushall'):
                with self.subTest(key=key, value=value):
                    observed, log = self.run_probe(inherited={key: value})
                    self.assertEqual(observed, (value if key == 'TU_DEBUG' else '<unset>',
                        value if key == 'TOTK_FRAMEGEN_LEAD_REFRESHES' else '<unset>', 2, 0))
                    self.assertIn('inactive reason=explicit-driver-or-lead', log)
                    self.assertNotIn('effective TU_DEBUG=', log)
        observed, log = self.run_probe(inherited={'TU_DEBUG': 'private-value',
            'TOTK_FRAMEGEN_LEAD_REFRESHES': '2'})
        self.assertEqual(observed, ('private-value', '2', 2, 0))
        self.assertNotIn('private-value', log)

    def test_developer_overrides_are_final_and_menu_cannot_set_driver_flags(self):
        observed, _ = self.run_probe(developer='TU_DEBUG=\nTOTK_FRAMEGEN_LEAD_REFRESHES=invalid\n')
        self.assertEqual(observed, ('', 'invalid', 2, 0))
        observed, _ = self.run_probe(developer='TOTK_FRAMEGEN=off\n')
        self.assertEqual(observed, ('<unset>', '<unset>', 0, 0))
        observed, log = self.run_probe(profile={**PROFILE, 'TU_DEBUG': 'unexpected',
            'TOTK_FRAMEGEN_LEAD_REFRESHES': '2'})
        self.assertEqual(observed, ('noslabcs', '1', 1, 2))
        self.assertIn('ignored TU_DEBUG', log)
        self.assertIn('ignored TOTK_FRAMEGEN_LEAD_REFRESHES', log)

    def test_environment_allocation_failure_rolls_back_the_pair(self):
        for fail_at in (1, 2):
            with self.subTest(fail_at=fail_at):
                observed, log = self.run_probe(fail_at=fail_at)
                self.assertEqual(observed, ('<unset>', '<unset>', -1, fail_at))
                self.assertIn('inactive reason=environment-allocation-failed', log)
                self.assertNotIn('effective TU_DEBUG=', log)

    def test_startup_preserves_chip_policy_and_reports_after_mirror_before_driver_load(self):
        startup = production_function(FRONTEND.read_text(), 'start_game')
        ordered = ('settings_file(p);', 'env_file(p);', 'android_driver_env_policy();',
                   'android_lab_noslabcs_diagnostic();', 'log_mirror_start();',
                   'android_lab_noslabcs_report(lab_driver_diagnostic);', 'live_ctl_start();',
                   'driver_setup(a->internalDataPath);')
        positions = [startup.index(call) for call in ordered]
        self.assertEqual(positions, sorted(positions))


if __name__ == '__main__':
    unittest.main()
