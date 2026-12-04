"""Production API-entry policy and presenter waits; no Android/GPU claims."""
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


class FramegenOutputTimeline(unittest.TestCase):
    def compile_run(self, source, name='probe'):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            self.skipTest('A native C compiler is required')
        with tempfile.TemporaryDirectory(prefix='output-timeline-') as directory:
            path = Path(directory)
            if isinstance(source, Path):
                source_path = source
            else:
                source_path = path / (name + '.c')
                source_path.write_text(source)
            result = subprocess.run([*compiler, '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror',
                                     '-I', str(GFX), str(source_path), '-lm', '-o', str(path / name)],
                                    text=True, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(path / name)], text=True, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def test_real_api_entries_phase_reservation_and_deadlines(self):
        self.assertIn('passed (CPU policy only)', self.compile_run(GFX / 'test_framegen_output_timeline.c'))

    def test_native_profile_lead_getter_preserves_explicit_values_and_latches(self):
        source = (GFX / 'vk_framegen.c').read_text()
        # The shared extractor recognizes file-local definitions. Only linkage
        # changes here; the getter's complete production body is compiled.
        source = source.replace('unsigned vk_fg_lead_refreshes(void)',
                                'static unsigned vk_fg_lead_refreshes(void)', 1)
        body = production_function(source, 'vk_fg_lead_refreshes')
        self.assertIn('native profile lead: passed', self.compile_run(LEAD_PRELUDE + body + LEAD_MAIN))

    def test_pending_native_budget_retains_job_until_ready_yield_or_deadline(self):
        source = (GFX / 'vk_draw.c').read_text()
        body = production_function(source, 'pres_output_completion_wait')
        self.assertIn('pending presenter: passed', self.compile_run(WAIT_PRELUDE + body + WAIT_MAIN))

    def test_actual_real_reservation_and_enqueue_share_publication_floor(self):
        source = (GFX / 'vk_draw.c').read_text()
        body = ''.join(production_function(source, name) for name in
                       ('pres_enqueue_locked', 'pres_output_enqueue'))
        self.assertIn('atomic reservation: passed', self.compile_run(QUEUE_PRELUDE + body + QUEUE_MAIN))


LEAD_PRELUDE = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include "framegen_output_timeline.h"
static _Atomic int fg_lead_config=-1;
'''
LEAD_MAIN = r'''
static void option(const char *key,const char *value) {
    assert(!(value ? setenv(key,value,1):unsetenv(key)));
}
static void profile(const char *target,const char *cap,const char *override,unsigned expected) {
    option("TOTK_FG_OUTPUT_HZ",target);option("TOTK_FG_REAL_CAP_HZ",cap);
    option("TOTK_FRAMEGEN_LEAD_REFRESHES",override);
    atomic_store(&fg_lead_config,-1);
    assert(vk_fg_lead_refreshes()==expected);
    option("TOTK_FRAMEGEN_LEAD_REFRESHES",expected==2 ? "1":"2");
    option("TOTK_FG_OUTPUT_HZ",NULL);option("TOTK_FG_REAL_CAP_HZ",NULL);
    assert(vk_fg_lead_refreshes()==expected); /* Fixed for the run, not a live setting. */
}
int main(void) {
    option("TOTK_FRAMEGEN","adaptive");option("TOTK_FRAMEGEN_ENGINE","qcom");
    option("TOTK_FG_ADAPTIVE_SLOTS","0");
    profile("90","30",NULL,2);profile("120","30",NULL,2);
    profile("60","30",NULL,1);profile("120","60",NULL,1);
    profile("90","60",NULL,1);profile("73","60",NULL,1);
    profile("120",NULL,NULL,1);profile(NULL,"30",NULL,1);
    profile("120","30","1",1);profile("120","30","",1);
    profile("120","30","invalid",1);profile("120","30","02",1);
    profile("60","30","2",2);profile("120","60","2",2);
    option("TOTK_FG_ADAPTIVE_SLOTS","1");profile("120","30",NULL,1);
    option("TOTK_FG_ADAPTIVE_SLOTS","0");option("TOTK_FRAMEGEN","locked");
    profile("120","30",NULL,1);profile("120","30","2",2);
    puts("native profile lead: passed");return 0;
}
'''

WAIT_PRELUDE = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <errno.h>
#include "framegen_completion.h"
#include "framegen_adaptive_present.h"
#include "framegen_output_timeline.h"
typedef struct {
    unsigned output_timeline; int generated;
    struct {unsigned completion_result;} job;
    runtime_present_timeline_entry display_timeline;
    uint64_t source_reference,output_reference;
} pres_buf;
static pres_buf g_pres[1];
static int g_adaptive_presenting=0,g_win_mu,g_adaptive_commit_cv;
static unsigned locked, probes, harvests, waits, queued, desired_state;
static uint64_t now,ready_at,expected_wake,harvest_delay;
static int yield_real,stop_window;
#define DIE(...) abort()
static uint64_t host_now_ns(void) { return now; }
static int pthread_mutex_lock(int *m) {(void)m; assert(!locked);locked=1;return 0;}
static int pthread_mutex_unlock(int *m) {(void)m;assert(locked);locked=0;return 0;}
static vk_fg_completion_probe vk_fg_completion_preflight(unsigned index) {
    assert(!index && !locked); probes++;
    return (vk_fg_completion_probe){.state=now>=ready_at ? desired_state:VK_FG_COMPLETION_PENDING};
}
static void vk_fg_qcom_try_harvest(void) { assert(!locked);harvests++;now+=harvest_delay; }
static fg_adaptive_present_result pres_adaptive_decide_locked(pres_buf *b) {
    assert(locked);
    if (stop_window) return FG_ADAPTIVE_PRESENT_WINDOW;
    if (now>=b->display_timeline.deadline_ns) return FG_ADAPTIVE_PRESENT_EXPIRED;
    return yield_real ? FG_ADAPTIVE_PRESENT_YIELD:FG_ADAPTIVE_PRESENT_APPLY;
}
static fg_adaptive_present_result pres_adaptive_wait_locked(pres_buf *b) {
    return pres_adaptive_decide_locked(b);
}
static void pres_adaptive_cond_locked(void) { assert(locked); }
static int pthread_cond_timedwait(int *c,int *m,const struct timespec *absolute) {
    (void)c;(void)m;assert(locked); waits++;
    uint64_t wake=(uint64_t)absolute->tv_sec*1000000000+(uint64_t)absolute->tv_nsec;
    assert(wake>now && wake<=now+500000 && wake<=g_pres[0].display_timeline.deadline_ns);
    if (expected_wake) assert(wake==expected_wake);
    now=wake;return ETIMEDOUT;
}
static void pres_queue_locked(int index) {assert(locked && !index);queued++;}
'''
WAIT_MAIN = r'''
static void reset(void) {
    *g_pres=(pres_buf){.output_timeline=1,.generated=1,.display_timeline={.deadline_ns=2000000},
        .source_reference=41,.output_reference=42};
    locked=probes=harvests=waits=queued=0;g_adaptive_presenting=0;
    yield_real=stop_window=0;now=1000000;ready_at=1500000;
    desired_state=VK_FG_COMPLETION_READY;expected_wake=harvest_delay=0;
}
static void retained(void) {
    assert(!locked && !g_pres[0].job.completion_result);
    assert(g_pres[0].source_reference==41 && g_pres[0].output_reference==42);
}
int main(void) {
    reset();
    assert(pres_output_completion_wait(g_pres)==FG_ADAPTIVE_PRESENT_APPLY);
    assert(waits==1 && harvests==1 && now==ready_at);retained();
    reset();ready_at=UINT64_MAX;expected_wake=1500000;yield_real=1;
    assert(pres_output_completion_wait(g_pres)==FG_ADAPTIVE_PRESENT_YIELD);
    assert(queued==1 && !waits && !harvests && !probes && g_adaptive_presenting==-1);retained();
    yield_real=0;ready_at=now;
    assert(pres_output_completion_wait(g_pres)==FG_ADAPTIVE_PRESENT_APPLY);retained();
    reset();ready_at=UINT64_MAX;now=1750000;expected_wake=2000000;
    assert(pres_output_completion_wait(g_pres)==FG_ADAPTIVE_PRESENT_EXPIRED);
    assert(waits==1 && !queued && now==g_pres[0].display_timeline.deadline_ns);retained();
    reset();now=1750000;ready_at=2000000;harvest_delay=300000;
    assert(pres_output_completion_wait(g_pres)==FG_ADAPTIVE_PRESENT_EXPIRED);
    assert(!waits && harvests==1 && now>g_pres[0].display_timeline.deadline_ns);retained();
    reset();ready_at=UINT64_MAX;stop_window=1;
    assert(pres_output_completion_wait(g_pres)==FG_ADAPTIVE_PRESENT_WINDOW);
    assert(!waits && !queued);retained();
    reset();ready_at=now;desired_state=VK_FG_COMPLETION_REFUSED;
    assert(pres_output_completion_wait(g_pres)==FG_ADAPTIVE_PRESENT_APPLY);
    assert(probes==1 && !waits && !harvests);retained(); /* Existing cleanup retains authority. */
    reset();g_pres[0].output_timeline=0;
    assert(pres_output_completion_wait(g_pres)==FG_ADAPTIVE_PRESENT_APPLY && !probes);retained();
    reset();g_pres[0].job.completion_result=1;
    assert(pres_output_completion_wait(g_pres)==FG_ADAPTIVE_PRESENT_APPLY && !probes);
    assert(g_pres[0].job.completion_result==1);
    puts("pending presenter: passed");return 0;
}
'''

QUEUE_PRELUDE = r'''
#define __ANDROID__ 1
#define TOTK_ANDROID_APP 1
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdatomic.h>
#include "framegen_output_timeline.h"
#include "framegen_adaptive_present.h"
typedef struct {unsigned begun;} job;
typedef struct {
    uint64_t generation,desired_ns,copy_open_ns,refresh_ns,output_clock_generation;
    uint64_t timeline_frame,slot_skipped,enqueue_ns;
    unsigned timeline_role,interval;
    int zero,timeline_display,discard;
    _Atomic int credited;
    runtime_present_timeline_entry display_timeline;
    job job;
} pres_buf;
static pres_buf g_pres[4];
static int g_win_mu,g_pres_cv,window=1;static int *g_win=&window;
static uint64_t g_win_generation=3,g_output_window_generation,g_output_last_real_ns;
static int g_win_display_id=0,g_pres_timeline=1,g_pres_trace,g_pres_slot_diag;
static unsigned locked,queued,signals,credits,snapshot_reads;
static uint64_t now=1001000000,publication_floor_on_lock;
static int clock_available=1;
static runtime_present_timelines fixture_clock;
static fg_adaptive_present_state g_adaptive_publication;
static uint64_t host_now_ns(void) {return now;}
static unsigned vk_fg_lead_refreshes(void) {return 1;}
static int pthread_mutex_lock(int *m) {
    (void)m;assert(!locked);locked=1;
    if (publication_floor_on_lock) g_adaptive_publication=(fg_adaptive_present_state){
        .generation=3,.last_slot=publication_floor_on_lock};
    return 0;
}
static int pthread_mutex_unlock(int *m) {(void)m;assert(locked);locked=0;return 0;}
static int pthread_cond_signal(int *c) {(void)c;assert(locked);signals++;return 0;}
static void vk_present_job_begin(job *j) {assert(locked);j->begun++;}
void runtime_android_present_credit(int delta) {assert(locked && delta==1);credits++;}
int runtime_android_output_timeline_display_id(void) {return 0;}
int runtime_android_output_timelines(runtime_present_timelines *out) {
    assert(locked);snapshot_reads++;if (!clock_available) return 0;*out=fixture_clock;return 1;
}
static uint64_t totk_ft_now(void) {return now;}
static void totk_ft_handoff(uint64_t f,uint64_t n) {(void)f;(void)n;}
static void totk_ft_present_slot(uint64_t f,uint64_t n,uint64_t s) {(void)f;(void)n;(void)s;}
static int fg_status_selected(void) {return 0;}
static void pres_queue_locked(int i) {
    assert(locked);queued++;
    assert(g_output_window_generation==g_pres[i].generation &&
        g_output_last_real_ns==g_pres[i].desired_ns);
    assert(g_adaptive_publication.generation!=g_pres[i].generation ||
        g_pres[i].desired_ns>g_adaptive_publication.last_slot || g_pres[i].discard);
}
'''
QUEUE_MAIN = r'''
int main(void) {
    fixture_clock=(runtime_present_timelines){.frame_ns=1000000000,.sampled_ns=1000500000,
        .generation=9,.refresh_ns=8333333,.count=8};
    for (unsigned i=0;i<fixture_clock.count;i++) {
        uint64_t expected=1020000000+i*UINT64_C(8333333);
        fixture_clock.entries[i]=(runtime_present_timeline_entry){expected,expected-9500000,100-i};
    }
    for (unsigned i=0;i<4;i++) g_pres[i]=(pres_buf){.generation=3,.zero=1,
        .display_timeline={.vsync_id=-1}};
    g_output_window_generation=3;g_output_last_real_ns=fixture_clock.entries[0].expected_ns;
    publication_floor_on_lock=fixture_clock.entries[2].expected_ns;
    runtime_present_timelines copied;
    fg_output_timeline_reservation reservation;
    assert(pres_output_enqueue(0,&copied,&reservation));
    assert(!locked && queued==1 && signals==1 && credits==1 && snapshot_reads==1);
    assert(reservation.index==3 && g_pres[0].desired_ns==fixture_clock.entries[3].expected_ns);
    assert(g_pres[0].display_timeline.vsync_id==97 && g_pres[0].timeline_role==RUNTIME_PRESENT_TIMELINE_REAL);
    assert(g_pres[0].job.begun==1 && atomic_load(&g_pres[0].credited));
    uint64_t first=g_pres[0].desired_ns;
    publication_floor_on_lock=0;
    assert(pres_output_enqueue(1,&copied,&reservation));
    assert(reservation.index==4 && g_pres[0].desired_ns==first);
    clock_available=0;
    assert(!pres_output_enqueue(2,&copied,&reservation));
    assert(g_pres[2].desired_ns==g_pres[1].desired_ns+1);
    assert(g_pres[2].display_timeline.vsync_id==-1 && !g_pres[2].timeline_role && !g_pres[2].refresh_ns);
    assert(!locked && queued==3 && signals==3 && credits==2);
    g_output_last_real_ns=(uint64_t)INT64_MAX;
    assert(!pres_output_enqueue(3,&copied,&reservation));
    assert(g_pres[3].discard && !g_pres[3].desired_ns && !g_pres[3].timeline_role);
    assert(!locked && queued==4 && signals==4 && credits==2);
    puts("atomic reservation: passed");return 0;
}
'''


if __name__ == '__main__':
    unittest.main()
