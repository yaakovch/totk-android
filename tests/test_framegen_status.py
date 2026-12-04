"""FG Lab observability: execute the production CPU panel and scoped log helper.

The panel fixture uses its exact CPU section, before Vulkan staging/publication,
so it needs no Android SDK, Vulkan loader or GPU. Android build and device tests
cover those boundaries separately; these checks never claim physical scanout.
"""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GFX = ROOT / 'games/totk/android/gfx'


class FramegenStatus(unittest.TestCase):
    def compile_run(self, text, extra=(), files=()):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            self.skipTest('A native C compiler is required')
        with tempfile.TemporaryDirectory(prefix='framegen-status-') as directory:
            tmp = Path(directory)
            for name, content in files:
                path = tmp / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
            source = tmp / 'probe.c'
            source.write_text(text)
            executable = tmp / 'probe'
            command = [*compiler, '-std=gnu11', '-D_GNU_SOURCE', '-O1',
                       '-I' + str(GFX), '-I' + str(tmp), *extra,
                       str(source), '-lm', '-o', str(executable)]
            build = subprocess.run(command, capture_output=True, text=True, timeout=60)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            result = subprocess.run([str(executable)], capture_output=True,
                                    text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def test_real_output_and_no_generation_state(self):
        header = (GFX / 'vk_overlay.h').read_text()
        panel_types = header[header.index('/* Preserve'):header.index('/* Pure CPU API.')]
        source = (GFX / 'vk_overlay.c').read_text()
        panel_cpu = source[source.index('#define MINV'):source.index('/* The recording thread owns')]
        includes = '''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
#include <limits.h>
#include <math.h>
#include <time.h>
#include <pthread.h>
#include "vk_present_slots.h"
'''
        probe = r'''
int main(void) {
    const uint64_t second=UINT64_C(1000000000),base=UINT64_C(1000000000);
    for (unsigned factor=2;factor<=4;factor++) {
        vk_overlay_panel p={.engine=VK_OVERLAY_FG_QCOM,.method=VK_OVERLAY_FG_EXTRAP,
            .state=VK_OVERLAY_FG_ACTIVE,.gpu_real_ms=-1,.temperature_mc=INT_MIN};
        vk_overlay_configure(&p,1920,1080,1,0,"tr");
        unsigned rate=30*factor;
        for (unsigned i=0;i<=rate;i++)
            vk_overlay_note_frame(&p,base+(uint64_t)i*second/rate,i%factor!=0);
        vk_overlay_text(&p,base+second);
        assert(fabs(p.real_fps-30)<.001 && fabs(p.fps-rate)<.001);
        assert(p.generated_window_shown==rate-30);
        assert(strstr(p.text,"REAL  30.0 OUT "));
        assert(strstr(p.fg_text,"ACTIVE") && strstr(p.gpu_text,"GEN/S"));
        /* An enabled backend cannot invent output while the scene is blocked. */
        for (unsigned i=1;i<=30;i++) vk_overlay_note_frame(&p,base+second+i*second/30,0);
        vk_overlay_text(&p,base+2*second);
        assert(p.generated_window_shown==0 && fabs(p.fps-30)<.001);
        assert(strstr(p.fg_text,"NO GEN") && strstr(p.gpu_text,"GEN/S   0"));
        assert(strstr(p.text,"REAL  30.0 OUT  30.0"));
        assert(p.counters.layout_rebuilds==1);
        /* A capability refusal keeps precedence over a zero-output summary. */
        p.state=VK_OVERLAY_FG_REFUSED;
        vk_overlay_text(&p,base+3*second);
        assert(strstr(p.fg_text,"REFUSED"));
    }
    vk_overlay_panel compact={.compact=1,.engine=VK_OVERLAY_FG_QCOM,
        .state=VK_OVERLAY_FG_ACTIVE,.gpu_real_ms=-1,.temperature_mc=INT_MIN};
    vk_overlay_configure(&compact,1920,1080,1,0,"tr");
    for (unsigned i=0;i<=120;i++)
        vk_overlay_note_frame(&compact,base+(uint64_t)i*second/120,i%2!=0);
    vk_overlay_text(&compact,base+second);
    assert(!strcmp(compact.text,"REAL  60.0 OUT 120.0"));
    assert(strlen(compact.text)<=VK_OVERLAY_COMPACT_FG_COLS);
    assert(compact.layout.rows==1 && !compact.layout.graph_w);
    puts("production CPU overlay: real/output and generation state passed");
    return 0;
}
'''
        output = self.compile_run(includes + panel_types + panel_cpu + probe)
        self.assertIn('production CPU overlay:', output)

    def test_logcat_is_scoped_to_output_profiles(self):
        probe = r'''
#include <assert.h>
#include "framegen_status_log.h"
static unsigned calls;
int __android_log_write(int priority,const char *tag,const char *line) {
    assert(priority==ANDROID_LOG_INFO && !strcmp(tag,"TotkFG"));
    assert(!strcmp(line,"requested=120 shown=90"));
    calls++;
    return 0;
}
int main(void) {
    unsetenv("TOTK_FRAMEGEN"); unsetenv("TOTK_FG_OUTPUT_HZ");
    fg_status_logcat("requested=%u shown=%u",120u,90u); assert(!calls);
    setenv("TOTK_FRAMEGEN","adaptive",1);
    fg_status_logcat("requested=%u shown=%u",120u,90u); assert(!calls);
    setenv("TOTK_FG_OUTPUT_HZ","120",1);
    fg_status_logcat("requested=%u shown=%u",120u,90u); assert(calls==1);
    setenv("TOTK_FRAMEGEN","locked",1);
    fg_status_logcat("requested=%u shown=%u",120u,90u); assert(calls==1);
    puts("scoped Android status logging passed");
    return 0;
}
'''
        stub = '#define ANDROID_LOG_INFO 4\nint __android_log_write(int,const char *,const char *);\n'
        output = self.compile_run(probe, ('-D__ANDROID__', '-DTOTK_ANDROID_APP'),
                                  (('android/log.h', stub),))
        self.assertIn('scoped Android status logging passed', output)

    def test_mirrored_counters_are_evaluated_once(self):
        probe = r'''
#include <assert.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
static char file_line[2048],cat_line[2048];
static unsigned file_calls,cat_calls;
static void file_log(const char *format,...) {
    va_list args; va_start(args,format);
    vsnprintf(file_line,sizeof file_line,format,args); va_end(args);
    file_calls++;
}
#define LOGV(...) file_log(__VA_ARGS__)
#include "framegen_status_log.h"
int __android_log_write(int priority,const char *tag,const char *line) {
    assert(priority==ANDROID_LOG_INFO && !strcmp(tag,"TotkFG"));
    snprintf(cat_line,sizeof cat_line,"%s",line); cat_calls++;
    return 0;
}
int main(void) {
    setenv("TOTK_FRAMEGEN","adaptive",1);
    setenv("TOTK_FG_OUTPUT_HZ","120",1);
    _Atomic unsigned shown=90,missed=12;
    FG_STATUS_LOG("shown=%u missed=%u",atomic_exchange(&shown,0),atomic_exchange(&missed,0));
    assert(file_calls==1 && cat_calls==1 && !shown && !missed);
    assert(!strcmp(file_line,"shown=90 missed=12") && !strcmp(cat_line,file_line));
    unsetenv("TOTK_FG_OUTPUT_HZ");
    shown=30;
    FG_STATUS_LOG("shown=%u",atomic_exchange(&shown,0));
    assert(file_calls==2 && cat_calls==1 && !shown && !strcmp(file_line,"shown=30"));
    puts("single-evaluation mirrored counters passed");
}
'''
        stub = '#define ANDROID_LOG_INFO 4\nint __android_log_write(int,const char *,const char *);\n'
        output = self.compile_run(probe, ('-D__ANDROID__', '-DTOTK_ANDROID_APP'),
                                  (('android/log.h', stub),))
        self.assertIn('single-evaluation mirrored counters passed', output)


if __name__ == '__main__':
    unittest.main()
