"""Execute the production adaptive-runtime -> NVN -> Android-period contract.

The clock, window and unrelated FPS policies are host doubles. Production
runtime selection, acquisition, NVN tick/period conversion and Android interval
multiplication run unchanged. This does not measure a GPU or physical scanout.
"""
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'games/totk/runtime'
GFX = ROOT / 'games/totk/android/gfx'
NVN = ROOT / 'games/totk/third_party/d2r_gfx/gfx/nvn'


def section(source, start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


def function(source, name):
    match = re.search(r'^.*\b' + re.escape(name) + r'\([^;\n]*\)\s*\{', source, re.M)
    if match is None:
        raise AssertionError('missing production function ' + name)
    depth, end = 1, source.index('{', match.start()) + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end] + '\n'


class FramegenOutputPacing(unittest.TestCase):
    def test_four_physical_refreshes_survive_the_real_hle_and_android_period_path(self):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            self.skipTest('A native C compiler is required')
        producer = (NVN / 'hle_nvn.c').read_text()
        frontend = (RUNTIME / 'frontend_android.c').read_text()
        stubs = (GFX / 'nvn_stubs.c').read_text()
        source = r'''
#include <assert.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "fps_adaptive_runtime.h"
#include "vk_present_slots.h"
#include "uncapped_display_lock.h"
#define LOG(...) do { if (0) fprintf(stderr, __VA_ARGS__); } while (0)
enum { MFX_OFF, MFX_HALF, MFX_30, MFX_MAX };
#define UNCAPPED_HZ 120
typedef struct { int interval; } win_t;
static int g_uncapped, g_paced_hz, g_hz = -1, g_display_mode;
static int g_use_guest_ticks;
static int g_uncapped_display_lock, g_uncapped_display_slots, g_uncapped_display_margin;
static unsigned g_fps_auto_ticks;
static int display_pace_on, present_slots_on = 1, acquire_clock_on_flag, display_pace_ready = 1;
static pthread_mutex_t display_mu = PTHREAD_MUTEX_INITIALIZER;
static uint64_t display_period_ns, now = 1000000000;
static struct { uint64_t frame_ns; } display_clock = {.frame_ns = 1000000000};
static uint64_t now_ns(void) { return now; }
static int mfx_enabled(void) { return MFX_OFF; }
static int dm_detclock_enabled(void) { return 0; }
static int acquire_clock_on(void) { return acquire_clock_on_flag; }
static int runtime_android_fps_auto_active(void) { return 0; }
static unsigned runtime_android_fps_auto_acquire(unsigned ticks) { return ticks; }
static unsigned hybrid_acquire(unsigned ticks) { return ticks; }
static int runtime_fps_hybrid_selected(void) { return 0; }
static int runtime_android_display_pace_active(void) { return display_pace_on; }
static int runtime_android_display_hz(void) { return (int)((1000000000 + display_period_ns / 2) / display_period_ns); }
static unsigned (*runtime_cutscene_present_ticks)(unsigned, uint64_t);
static int uncapped_interval_on(void) { const char *e = getenv("TOTK_UNCAPPED_INTERVAL"); return e && atoi(e); }
'''
        # This state variable shares the HLE predicate's name only because the
        # normally separate translation units are combined in this host probe.
        period = function(frontend, 'runtime_android_display_period')
        self.assertIn('!acquire_clock_on)', period)
        source += period.replace('!acquire_clock_on)', '!acquire_clock_on_flag)')
        source += ('static uint64_t runtime_android_acquire_period(unsigned interval) { '
                   'return acquire_clock_on_flag ? runtime_android_display_period(interval) : 0; }\n')
        source += section(stubs, 'int mtl_display_hz(void) { return runtime_android_display_pace_active()',
                          'int mtl_link_wait_tick(')
        source += section(producer, 'static int uncapped_now(void)', '/* 30+30 on a display')
        source += section(producer, 'static int mfx_own_clock(void)', '/* Opt-in until live scene/clock')
        source += section(producer, 'static int uncapped_cap(', 'void nvn_present_config(')
        source += section(producer, 'static void present_cfg(', '/* Exercise production policy,')
        source += 'static void production_acquire_policy(const win_t *o) {\n'
        source += section(producer, '    unsigned guest_ticks = o->interval > 0', '    // 垂直同步阻塞')
        source += '}\n'
        source += r'''
int main(int argc, char **argv) {
    assert(argc == 3);
    assert(!setenv("TOTK_FRAMEGEN", "adaptive", 1));
    assert(!setenv("TOTK_FRAMEGEN_ENGINE", "qcom", 1));
    assert(!setenv("TOTK_FPS60", "1", 1));
    assert(!setenv("TOTK_REALTIME", "1", 1));
    assert(!setenv("TOTK_PRESENT_SLOTS", "1", 1));
    assert(!setenv("TOTK_NATIVE_UI", "1", 1));
    assert(!setenv("TOTK_FPS_AUTO", "0", 1));
    assert(!setenv("TOTK_UNCAPPED", "0", 1));
    assert(!setenv("TOTK_ASYNC_REPLAY", "0", 1));
    assert(!setenv("DM_PRESENT_INTERVAL", "game", 1));
    assert(!setenv("DM_PRESENT_HZ", "120", 1));
    assert(!setenv("TOTK_FG_ADAPTIVE_SLOTS", "0", 1));
    assert(!setenv("TOTK_ACQUIRE_SLACK", "0", 1));
    assert(!setenv("TOTK_ACQUIRE_CLOCK", "0", 1));
    assert(!setenv("TOTK_PACE", "0", 1));
    assert(!setenv("TOTK_MFX", "0", 1));
    assert(!setenv("DM_DETCLOCK", "0", 1));
    assert(!setenv("TOTK_FG_REAL_CAP_HZ", argv[1], 1));
    assert(!setenv("TOTK_FG_OUTPUT_HZ", argv[2], 1));
    assert(runtime_fps_adaptive_selected());
    unsigned configured_cap = (unsigned)atoi(argv[1]), target = (unsigned)atoi(argv[2]);
    unsigned cap = configured_cap < target ? configured_cap : target;
    assert(runtime_fps_adaptive_real_cap_hz() == cap);
    win_t window = {.interval = 2};
    /* Both independent startup and refresh changes: the immutable measured
     * period stays authoritative even though launch requests120 throughout. */
    const uint64_t refreshes[] = {8333333, 16666667, 8333333, 16650000, 8325000};
    const unsigned clocks[] = {120, 60, 120, 60, 120};
    for (unsigned clock = 0; clock < sizeof clocks / sizeof *clocks; clock++) {
        display_period_ns = refreshes[clock];
        unsigned expected = (clocks[clock] + cap - 1) / cap;
        for (unsigned guest = 1; guest <= 2; guest++) {
            window.interval = (int)guest;
            now += 100000000;
            production_acquire_policy(&window);
            assert(window.interval == (int)guest); /* No guest controller rewrite. */
            assert(g_fps_auto_ticks == expected);
            assert(present_ticks(&window) == expected);
            assert(present_period(&window) == expected * display_period_ns);
            assert(runtime_android_display_period(expected) == expected * display_period_ns);
            assert(vk_present_slots_interval(present_period(&window) / 1e9,
                                            display_period_ns) == expected);
            assert(!uncapped_now() && !g_display_mode);
            if (cap == 30 && clocks[clock] == 120) assert(expected == 4);
        }
    }
    puts("pass: adaptive acquire -> NVN ticks -> Android physical period");
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='totk-framegen-output-pacing-') as directory:
            path = Path(directory) / 'probe.c'
            binary = Path(directory) / 'probe'
            path.write_text(source)
            android = Path(directory) / 'android'
            android.mkdir()
            # The host exercises Android pacing, not Android's diagnostic sink.
            (android / 'log.h').write_text(
                '#define ANDROID_LOG_INFO 4\n'
                'static inline int __android_log_write(int level,const char *tag,const char *line) '
                '{ (void)level; (void)tag; (void)line; return 0; }\n')
            flags = [arg for name in ('CPPFLAGS', 'CFLAGS', 'LDFLAGS')
                     for arg in shlex.split(os.environ.get(name, ''))]
            result = subprocess.run([
                *compiler, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-D_GNU_SOURCE',
                '-D__ANDROID__', '-DTOTK_ANDROID_APP', '-DGPU_VK', '-DTOTK_GAME_V143=1',
                '-I', directory, '-I', str(GFX), '-I', str(RUNTIME), str(path), str(RUNTIME / 'fps_adaptive_runtime.c'),
                *flags, '-lm', '-pthread', '-o', str(binary)], capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for real, target in ((30, 60), (30, 90), (30, 120), (60, 120), (60, 45), (60, 30)):
                with self.subTest(real=real, target=target):
                    result = subprocess.run([str(binary), str(real), str(target)],
                                            capture_output=True, text=True, timeout=15)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn('pass: adaptive acquire', result.stdout)


if __name__ == '__main__':
    unittest.main()
