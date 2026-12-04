"""Compile the production child receipt/wait path with deterministic CPU clocks.

These fixtures prove exact-ticket ownership, bounded deadline/lifecycle handling,
and diagnostic scope. They do not claim Vulkan/GL or device performance success.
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
GFX = ROOT / 'games/totk/android/gfx'
DRAW = GFX / 'vk_draw.c'


class FramegenSiblingDiagnostic(unittest.TestCase):
    def compile_run(self, source, define=None):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            self.skipTest('A native C compiler is required')
        with tempfile.TemporaryDirectory(prefix='framegen-sibling-') as directory:
            path = Path(directory)
            (path / 'probe.c').write_text(source)
            flags = [] if define is None else [f'-DTOTK_FG_LAB_DIAG_SERIAL_SIBLINGS={define}']
            result = subprocess.run([
                *compiler, '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror',
                *flags, '-I', str(GFX), str(path / 'probe.c'), '-o', str(path / 'probe')
            ], text=True, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(path / 'probe')], text=True, capture_output=True,
                                    timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def test_default_off_and_exact_fixed_profile_scope(self):
        source = DRAW.read_text()
        body = production_function(source, 'pres_sibling_diagnostic_selected')
        for define in (None, '0', '1', '2', '-1'):
            with self.subTest(define=define):
                self.assertIn('sibling scope: passed',
                              self.compile_run(SCOPE_PRELUDE + body + SCOPE_MAIN, define))

    def test_actual_receipt_and_bounded_wait_preserve_owned_jobs(self):
        source = DRAW.read_text()
        start = source.index('typedef struct {', source.index('/* A producer-local receipt'))
        end = source.index('static int pres_sibling_diagnostic_selected', start)
        types = source[start:end]
        functions = ''.join(production_function(source, name) for name in (
            'pres_sibling_capture', 'pres_sibling_current', 'pres_sibling_wait',
            'pres_sibling_report'))
        self.assertIn('sibling production wait: passed',
                      self.compile_run(WAIT_PRELUDE + types + functions + WAIT_MAIN, '1'))

    def test_queue_receipt_and_loop_retain_existing_retirement_boundary(self):
        source = DRAW.read_text()
        generated = production_function(source, 'present_generated')
        self.assertLess(generated.index('if (receipt) *receipt='),
                        generated.index('if (!midpoint'))
        seal = generated.index('b->fence=vk_submit_now();')
        queue = generated.index('pres_queue_locked(i);', seal)
        capture = generated.index('pres_sibling_capture(receipt,b);', queue)
        unlock = generated.index('pthread_mutex_unlock(&g_win_mu);', capture)
        self.assertLess(seal, queue)
        self.assertLess(queue, capture)
        self.assertLess(capture, unlock)
        loop_start = source.index('int serial_siblings=b->output_timeline &&')
        lease_end = source.index('if (adaptive_lease) (void)vk_replay_lease_end(adaptive_lease,0);',
                                 loop_start)
        loop = source[loop_start:lease_end]
        wait = loop.index('pres_sibling_wait(&sibling)')
        stop = loop.index('if (result!=PRES_SIBLING_READY) break;', wait)
        issue = loop.index('present_generated(', stop)
        self.assertLess(wait, stop)
        self.assertLess(stop, issue)
        self.assertIn('serial_siblings ? &sibling:NULL', loop)
        self.assertNotIn('return;', loop)
        for forbidden in ('vk_fg_complete(', 'vk_fg_completion_preflight(',
                          'vk_fg_qcom_harvest(', 'vk_fg_qcom_try_harvest('):
            self.assertNotIn(forbidden, loop)
            self.assertNotIn(forbidden, production_function(source, 'pres_sibling_wait'))


SCOPE_PRELUDE = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include "framegen_output_timeline.h"
'''
SCOPE_MAIN = r'''
static void option(const char *key,const char *value) {
    assert(!(value ? setenv(key,value,1):unsetenv(key)));
}
static void check(const char *mode,const char *engine,const char *slots,
        const char *target,const char *cap,int selected) {
    option("TOTK_FRAMEGEN",mode);option("TOTK_FRAMEGEN_ENGINE",engine);
    option("TOTK_FG_ADAPTIVE_SLOTS",slots);option("TOTK_FG_OUTPUT_HZ",target);
    option("TOTK_FG_REAL_CAP_HZ",cap);
#if defined(TOTK_FG_LAB_DIAG_SERIAL_SIBLINGS) && TOTK_FG_LAB_DIAG_SERIAL_SIBLINGS == 1
    assert(pres_sibling_diagnostic_selected()==selected);
#else
    (void)selected;assert(!pres_sibling_diagnostic_selected());
#endif
}
int main(void) {
    option("TOTK_FG_LAB_DIAG_SERIAL_SIBLINGS","1"); /* Env cannot enable a build diagnostic. */
    check("adaptive","qcom","0","90","30",1);
    check("adaptive","qcom","0","120","30",1);
    check("adaptive","qcom","0","60","30",0);
    check("adaptive","qcom","0","120","60",0);
    check("adaptive","qcom","0","90","60",0);
    check("adaptive","qcom","0","120",NULL,0);
    check("adaptive","qcom","0","120","030",0);
    check("adaptive","qcom","0","120","",0);
    check("adaptive","qcom","0","120","invalid",0);
    check("adaptive","qcom","0",NULL,"30",0);
    check("adaptive","qcom","0","0120","30",0);
    check("adaptive","qcom","0","73","30",0);
    check("adaptive","qcom","1","120","30",0);
    check("adaptive","qcom",NULL,"120","30",0);
    check("adaptive","qcom","invalid","120","30",0);
    check("locked","qcom","0","120","30",0);
    check("off","qcom","0","120","30",0);
    check("adaptive","lsfg","0","120","30",0);
    puts("sibling scope: passed");return 0;
}
'''

WAIT_PRELUDE = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#define __ANDROID__ 1
#define TOTK_ANDROID_APP 1
#define GPU_VK 1
#include "framegen_output_timeline.h"
#include "../../runtime/fps_adaptive_runtime.h"
typedef struct {
    uint64_t fence,source_fence,frame,adaptive_epoch,generation;
    uint64_t output_clock_generation,refresh_ns;
    int generated,discard,adaptive_slots,zero,output_timeline,timeline_role,timeline_display;
    runtime_present_timeline_entry display_timeline;
    unsigned completion_result,busy,source_references,lease_references;
} pres_buf;
static uint64_t now,ready_at,expected_ticket,poll_cost;
static unsigned polls,sleeps,locked,recorder_owned,logs;
static int sleep_error,interrupt_once,on_sleep,on_poll;
static int g_win_mu,g_pres_timeline,g_win_display_id,clock_display,clock_available;
static uint64_t g_win_generation;
static void *g_win;
static runtime_fps_adaptive_frame stamp;
static runtime_present_timelines clock_state;
static uint64_t host_now_ns(void) { return now; }
runtime_fps_adaptive_frame runtime_fps_adaptive_snapshot(void) {return stamp;}
int runtime_android_output_timelines(runtime_present_timelines *out) {
    assert(locked);if (!clock_available) return 0;*out=clock_state;return 1;
}
int runtime_android_output_timeline_display_id(void) {assert(locked);return clock_display;}
static int pthread_mutex_lock(int *m) {assert(m==&g_win_mu && !locked);locked=1;return 0;}
static int pthread_mutex_unlock(int *m) {assert(m==&g_win_mu && locked);locked=0;return 0;}
static void change(int event) {
    switch(event) {
        case 0:break;
        case 1:stamp.epoch++;break;
        case 2:stamp.eligible=0;break;
        case 3:g_win=NULL;break;
        case 4:g_win_generation++;break;
        case 5:g_win_display_id++;break;
        case 6:clock_state.generation++;break;
        case 7:clock_state.refresh_ns++;break;
        case 8:clock_available=0;break;
        case 9:clock_state.frame_ns=1;clock_state.sampled_ns=1;break;
        case 10:clock_display=-1;break;
        case 11:g_pres_timeline=0;break;
        default:abort();
    }
}
static int mtl_wait(uint64_t ticket,uint64_t timeout) {
    assert(!locked && recorder_owned && ticket==expected_ticket && !timeout);
    polls++;now+=poll_cost;change(on_poll);on_poll=0;return now>=ready_at;
}
static int fixture_clock_nanosleep(clockid_t clock,int flags,const struct timespec *until,
        struct timespec *remain) {
    assert(!locked && recorder_owned && clock==CLOCK_MONOTONIC && flags==TIMER_ABSTIME && !remain);
    uint64_t wake=(uint64_t)until->tv_sec*UINT64_C(1000000000)+(uint64_t)until->tv_nsec;
    assert(wake>now && wake-now<=UINT64_C(500000));
    assert(wake<=UINT64_C(1002000000)); /* Original immutable child deadline. */
    sleeps++;
    if (sleep_error) return sleep_error;
    if (interrupt_once) {interrupt_once=0;now+=1000;return EINTR;}
    now=wake;change(on_sleep);on_sleep=0;return 0;
}
#define clock_nanosleep fixture_clock_nanosleep
static void fixture_log(const char *format,...) {
    assert(strstr(format,"TOTK_FG_LAB_DIAG_SERIAL_SIBLINGS=1"));logs++;
}
#define FG_STATUS_LOG(...) fixture_log(__VA_ARGS__)
'''

WAIT_MAIN = r'''
static pres_buf reset(void) {
    now=UINT64_C(1000000000);ready_at=now;expected_ticket=73;poll_cost=0;
    polls=sleeps=locked=logs=0;recorder_owned=1;
    sleep_error=interrupt_once=on_sleep=on_poll=0;
    g_pres_timeline=clock_available=1;g_win=(void *)1;
    g_win_generation=7;g_win_display_id=clock_display=0;
    stamp=(runtime_fps_adaptive_frame){.epoch=5,.eligible=1,.present_id=42};
    clock_state=(runtime_present_timelines){.generation=11,.refresh_ns=8333333,
        .frame_ns=now,.sampled_ns=now,.count=1,.preferred=0,
        .entries={{.vsync_id=200,.expected_ns=1012000000,.deadline_ns=1004000000}}};
    return (pres_buf){.fence=73,.source_fence=68,.frame=42,.adaptive_epoch=5,.generation=7,
        .output_clock_generation=11,.refresh_ns=8333333,.generated=1,.zero=1,.output_timeline=1,
        .timeline_role=RUNTIME_PRESENT_TIMELINE_GENERATED,.timeline_display=0,
        .display_timeline={.vsync_id=199,.expected_ns=1010000000,.deadline_ns=1002000000},
        .completion_result=0,.busy=1,.source_references=3,.lease_references=1};
}
static pres_sibling_receipt capture(pres_buf *b) {
    pres_sibling_receipt r={0};locked=1;pres_sibling_capture(&r,b);locked=0;
    assert(r.ticket==73 && r.source_ticket==68 && r.frame==42);
    assert(r.timeline.vsync_id==199 && r.timeline.deadline_ns==1002000000);
    return r;
}
static void unchanged(const pres_buf *b,const pres_buf *before,
        const pres_sibling_receipt *r,const pres_sibling_receipt *saved) {
    assert(!memcmp(b,before,sizeof(*b)) && !memcmp(r,saved,sizeof(*r)));
    assert(!locked && recorder_owned);
}
int main(void) {
    pres_buf b=reset(),before=b;pres_sibling_receipt r=capture(&b),saved=r;
    assert(pres_sibling_wait(&r)==PRES_SIBLING_READY && polls==1 && !sleeps);
    unchanged(&b,&before,&r,&saved);

    b=reset();before=b;r=capture(&b);saved=r;ready_at=now+700000;
    assert(pres_sibling_wait(&r)==PRES_SIBLING_READY && polls==3 && sleeps==2);
    assert(now==1001000000);unchanged(&b,&before,&r,&saved);

    /* Exact copied ticket survives presenter slot recycling: never re-read b. */
    b=reset();r=capture(&b);saved=r;b.fence=900;b.display_timeline.deadline_ns=UINT64_MAX;
    b.source_references=0;b.busy=0;before=b;ready_at=now+1;
    assert(pres_sibling_wait(&r)==PRES_SIBLING_READY && polls==2 && sleeps==1);
    unchanged(&b,&before,&r,&saved);

    b=reset();before=b;r=capture(&b);saved=r;ready_at=UINT64_MAX;
    assert(pres_sibling_wait(&r)==PRES_SIBLING_DEADLINE && polls==4 && sleeps==4);
    assert(now==r.timeline.deadline_ns);unchanged(&b,&before,&r,&saved);

    /* A successful zero-wait poll cannot authorize an observation made late. */
    b=reset();before=b;r=capture(&b);saved=r;poll_cost=2000000;
    assert(pres_sibling_wait(&r)==PRES_SIBLING_DEADLINE && polls==1 && !sleeps);
    unchanged(&b,&before,&r,&saved);

    /* Every live boundary is checked after a pending sleep AND a ready poll. */
    for (int event=1;event<=11;event++) for (int ready=0;ready<2;ready++) {
        b=reset();before=b;r=capture(&b);saved=r;
        if (ready) on_poll=event;else {ready_at=UINT64_MAX;on_sleep=event;}
        assert(pres_sibling_wait(&r)==PRES_SIBLING_STALE);
        assert(polls==1 && sleeps==(ready?0u:1u));unchanged(&b,&before,&r,&saved);
    }

    b=reset();before=b;r=capture(&b);saved=r;ready_at=now+600000;interrupt_once=1;
    assert(pres_sibling_wait(&r)==PRES_SIBLING_READY && sleeps==3 && polls==4);
    unchanged(&b,&before,&r,&saved);
    b=reset();before=b;r=capture(&b);saved=r;ready_at=UINT64_MAX;sleep_error=EINVAL;
    assert(pres_sibling_wait(&r)==PRES_SIBLING_WAIT_ERROR && polls==1 && sleeps==1);
    unchanged(&b,&before,&r,&saved);

    for (unsigned bad=0;bad<11;bad++) {
        b=reset();r=capture(&b);
        switch(bad) {
            case 0:r.ticket=0;break;case 1:r.ticket=r.source_ticket;break;
            case 2:r.source_ticket=0;break;case 3:r.epoch=0;break;
            case 4:r.window_generation=0;break;case 5:r.clock_generation=0;break;
            case 6:r.refresh_ns=0;break;case 7:r.timeline.vsync_id=-1;break;
            case 8:r.timeline.deadline_ns=0;break;
            case 9:r.timeline.deadline_ns=r.timeline.expected_ns+1;break;
            case 10:r.timeline.expected_ns=UINT64_MAX;break;
        }
        saved=r;assert(pres_sibling_wait(&r)==PRES_SIBLING_MISSING && !polls && !sleeps);
        assert(!memcmp(&r,&saved,sizeof r));
    }
    assert(pres_sibling_wait(NULL)==PRES_SIBLING_MISSING);
    for (unsigned bad=0;bad<9;bad++) {
        b=reset();r=capture(&b);
        switch(bad) {
            case 0:b.fence=0;break;case 1:b.source_fence=0;break;
            case 2:b.fence=b.source_fence;break;case 3:b.generated=2;break;
            case 4:b.discard=1;break;case 5:b.adaptive_slots=1;break;
            case 6:b.zero=0;break;case 7:b.output_timeline=0;break;
            case 8:b.timeline_role=RUNTIME_PRESENT_TIMELINE_REAL;break;
        }
        locked=1;pres_sibling_capture(&r,&b);locked=0;
        assert(!r.ticket && pres_sibling_wait(&r)==PRES_SIBLING_MISSING && !polls && !sleeps);
    }

    /* Failure/success diagnostics are bounded, even in a continuous fault. */
    b=reset();r=capture(&b);
    for (unsigned frame=1;frame<300;frame++) for (unsigned state=0;state<5;state++)
        pres_sibling_report(&r,frame,2,(pres_sibling_result)state,now);
    assert(logs==5);pres_sibling_report(&r,300,2,PRES_SIBLING_READY,now);assert(logs==6);
    puts("sibling production wait: passed");return 0;
}
'''


if __name__ == '__main__':
    unittest.main()
