"""Fixed-4x measured-window admission with unchanged full actual completion.

Compiles production selectors/pre-admit/reserve and the actual budget headers.
Deterministic CPU measurements only; no Android, Vulkan or device FPS claim.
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


class FramegenOutputBudget(unittest.TestCase):
    def compile_run(self, source):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            self.skipTest('A native C compiler is required')
        with tempfile.TemporaryDirectory(prefix='framegen-output-budget-') as directory:
            path = Path(directory)
            if not isinstance(source, Path):
                (path / 'probe.c').write_text(source)
                source = path / 'probe.c'
            result = subprocess.run([
                *compiler, '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror',
                '-Wno-missing-field-initializers', '-I', str(GFX), str(source),
                '-lm', '-o', str(path / 'probe')
            ], text=True, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(path / 'probe')], text=True, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def test_fixed4_scope_recovery_and_three_child_actual_authority(self):
        source = (GFX / 'vk_framegen.c').read_text()
        functions = ''.join(production_function(source, name) for name in (
            'fg_adaptive_budget', 'fg_adaptive_budget_selected', 'fg_output_fixed4_budget',
            'fg_dispatch_budget_observe', 'fg_budget_pre_admit', 'fg_budget_reserve_work'))
        self.assertIn('fixed4 measured-window: passed',
                      self.compile_run(PRELUDE + functions + MAIN))

    def test_existing_full_budget_goldens(self):
        self.assertIn('framegen GPU budget goldens:',
                      self.compile_run(ROOT / 'tests/test_framegen_budget.c'))


PRELUDE = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <math.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define __ANDROID__ 1
#define TOTK_ANDROID_APP 1
#include "framegen_output_timeline.h"
#include "framegen_dispatch_trace.h"
#include "framegen_qcom_policy.h"
#include "framegen_budget_lsfg.h"
#include "framegen_budget_neural.h"
#include "framegen_budget_external.h"
static struct {
    int budget_override; fg_budget_policy budget; fg_qcom_prepared_policy prepared_budget;
    fg_neural_budget_policy neural_budget;
    fg_budget_decision budget_pre; uint64_t budget_frame,budget_pre_frame,budget_reserved_frame;
    uint64_t budget_pre_skips[2],budget_skips;
    uint64_t adaptive_budget_frames[FG_BUDGET_FRAMES];
    uint64_t adaptive_budget_admits,adaptive_budget_refusals,adaptive_budget_reservations;
} F;
_Thread_local fg_dispatch_trace *vk_fg_dispatch_trace_current;
_Atomic int vk_fg_terminal_owned_active;
static _Atomic int fg_adaptive_budget_config=-1;
static int adaptive,interpolating,lsfg,api_active,api_reads,locked,fg_stats_mu,status_lines;
static struct {const char *mode,*engine,*slots,*target,*cap,*prepared;} env;
static int vk_fg_adaptive(void) {return adaptive;}
static int vk_fg_interpolating(void) {return interpolating;}
static int vk_fg_lsfg_active(void) {return lsfg;}
static int vk_fg_neural_requested(void) {return 0;}
int runtime_android_output_timeline_active(void) {assert(!locked);api_reads++;return api_active;}
static char *fixture_getenv(const char *key) {
    assert(!locked);
    if (!strcmp(key,"TOTK_FRAMEGEN")) return (char *)env.mode;
    if (!strcmp(key,"TOTK_FRAMEGEN_ENGINE")) return (char *)env.engine;
    if (!strcmp(key,"TOTK_FG_ADAPTIVE_SLOTS")) return (char *)env.slots;
    if (!strcmp(key,"TOTK_FG_OUTPUT_HZ")) return (char *)env.target;
    if (!strcmp(key,"TOTK_FG_REAL_CAP_HZ")) return (char *)env.cap;
    if (!strcmp(key,"TOTK_FG_ADAPTIVE_BUDGET")) return (char *)env.prepared;
    abort();
}
#define getenv fixture_getenv
static int pthread_mutex_lock(int *mu) {assert(mu==&fg_stats_mu && !locked);locked=1;return 0;}
static int pthread_mutex_unlock(int *mu) {assert(mu==&fg_stats_mu && locked);locked=0;return 0;}
static void logging(const char *format,...) {(void)format;}
#define LOGV(...) logging(__VA_ARGS__)
static void status(const char *format,...) {
    assert(!locked && strstr(format,"completion=full-current-actual"));status_lines++;
}
#define FG_STATUS_LOG(...) status(__VA_ARGS__)
'''

MAIN = r'''
static void reset(void) {
    memset(&F,0,sizeof F);atomic_store(&fg_adaptive_budget_config,-1);
    atomic_store(&vk_fg_terminal_owned_active,0);
    adaptive=interpolating=api_active=1;lsfg=api_reads=locked=0;
    env.mode="adaptive";env.engine="qcom";env.slots="0";
    env.target="120";env.cap="30";env.prepared=NULL;
    vk_fg_dispatch_trace_current=NULL;
}
static void interval(fg_budget_policy *p,uint64_t frame,double real,double incremental) {
    uint64_t ticket=p->last_ticket+1;fg_budget_sample(p,ticket,real,1);
    if (incremental>=0) {
        ticket++;fg_budget_sample(p,ticket,incremental,1);fg_budget_synthetic(p,ticket,ticket);
    }
    fg_budget_seal(p,frame,ticket);
}
static void gap(double real,double incremental,uint64_t last) {
    interval(&F.budget,1,real,-1);interval(&F.budget,2,real,-1);
    interval(&F.budget,3,real,incremental);
    for (uint64_t frame=4;frame<=last;frame++) interval(&F.budget,frame,real,-1);
    F.budget_frame=last;F.budget.last_probe=last-1;
}
static void baseline_unchanged(void) {
    fg_budget_policy before=F.budget;
    fg_budget_decision expected=fg_budget_admit(&before,F.budget_frame+1);
    assert(fg_budget_pre_admit()==(expected.status==FG_BUDGET_ACCEPT));
    assert(!memcmp(&expected,&F.budget_pre,sizeof expected));
    assert(!memcmp(&before,&F.budget,sizeof before));
    expected=fg_budget_reserve(&before,F.budget_frame+1);
    assert(fg_budget_reserve_work()==(expected.status==FG_BUDGET_ACCEPT));
    assert(!memcmp(&expected,&F.budget_pre,sizeof expected));
    assert(!memcmp(&before,&F.budget,sizeof before) && !locked);
}
static void complete_current(double real,double each_gl,int invalid) {
    fg_budget_external external={0};fg_budget_external_group group={0};
    uint64_t frame=F.budget_frame+1,ticket=F.budget.last_ticket+1;
    for (unsigned i=0;i<3;i++) fg_budget_external_group_begin(&external,&group,frame);
    fg_budget_external_sample(&F.budget,&external,ticket,real,1);
    for (unsigned i=1;i<=3;i++) fg_budget_external_sample(&F.budget,&external,ticket+i,1,1);
    fg_budget_synthetic(&F.budget,ticket+1,ticket+3);
    vk_fg_completion_probe probe=fg_budget_external_completion_probe(&F.budget,&external,&group,frame);
    assert(probe.state==VK_FG_COMPLETION_PENDING && probe.reason==VK_FG_COMPLETION_UNSEALED);
    fg_budget_external_group_seal(&F.budget,&external,&group,frame);
    fg_budget_external_seal(&F.budget,&external,frame,ticket+3);
    for (unsigned i=0;i<2;i++) {
        fg_budget_external_group_end(&F.budget,&external,&group,frame,each_gl,1);
        probe=fg_budget_external_completion_probe(&F.budget,&external,&group,frame);
        assert(probe.state==VK_FG_COMPLETION_PENDING && probe.external_pending==2-i);
        assert(fg_budget_completed(&F.budget,frame).status==FG_BUDGET_MISSING);
    }
    fg_budget_external_group_end(&F.budget,&external,&group,frame,each_gl,!invalid);
    probe=fg_budget_external_completion_probe(&F.budget,&external,&group,frame);
    fg_budget_decision actual=fg_budget_completed(&F.budget,frame);
    if (invalid) {
        assert(probe.state==VK_FG_COMPLETION_REFUSED && actual.status==FG_BUDGET_MISSING);
    } else {
        double total=real+3+3*each_gl;
        assert(fabs(actual.total_ms-total)<1e-9);
        assert(actual.status==(total<=30 ? FG_BUDGET_ACCEPT:FG_BUDGET_OVERLOAD));
        assert(probe.state==(total<=30 ? VK_FG_COMPLETION_READY:VK_FG_COMPLETION_REFUSED));
        if (total>30) assert(probe.reason==VK_FG_COMPLETION_OVERLOAD);
    }
    assert(!fg_adaptive_budget_selected()); /* Never prepared predictive publication. */
}
int main(void) {
    /* Exact profile/API scope, preserving prepared and all other existing paths. */
    for (unsigned bad=0;bad<14;bad++) {
        reset();gap(20,4,8);
        switch(bad) {
            case 0:env.target="90";break;case 1:env.target="60";break;
            case 2:env.cap="60";break;case 3:env.cap=NULL;break;
            case 4:env.cap="030";break;case 5:env.slots=NULL;break;
            case 6:env.slots="1";break;case 7:env.target="0120";break;
            case 8:env.mode="locked";break;case 9:env.engine="lsfg";break;
            case 10:api_active=0;break;case 11:adaptive=0;break;
            case 12:atomic_store(&vk_fg_terminal_owned_active,1);break;
            case 13:env.target=NULL;break;
        }
        assert(!fg_output_fixed4_budget());baseline_unchanged();
        assert(!fg_adaptive_budget_selected());
    }
    assert(!status_lines);
    reset();gap(20,4,8);assert(fg_output_fixed4_budget() && status_lines==1);
    assert(fg_output_fixed4_budget() && status_lines==1);
    fg_budget_policy original=F.budget;
    assert(fg_budget_admit(&original,9).reason==FG_BUDGET_REASON_PROBE_RATE);
    assert(fg_budget_pre_admit() && F.budget_pre.stale_incremental && !F.budget_pre.probe);
    assert(F.budget_pre.total_ms==24 && !memcmp(&original,&F.budget,sizeof original));
    assert(fg_budget_reserve_work() && F.budget.reservations==1 && !F.budget.probes);
    assert(F.budget.last_probe==7 && F.budget_reserved_frame==9);
    assert(!fg_adaptive_budget_selected() && atomic_load(&fg_adaptive_budget_config)==-1);
    /* An admitted estimate never authorizes partial or over-limit current work. */
    complete_current(17.683,(30.15-17.683-3)/3,0);
    reset();gap(20,4,8);assert(fg_budget_pre_admit() && fg_budget_reserve_work());
    complete_current(17.806,(30.083-17.806-3)/3,0);
    reset();gap(20,4,8);assert(fg_budget_pre_admit() && fg_budget_reserve_work());
    complete_current(13.758,3,0);
    reset();gap(20,4,8);assert(fg_budget_pre_admit() && fg_budget_reserve_work());
    complete_current(13.758,3,1);

    reset();gap(27,4,8);
    assert(!fg_budget_pre_admit() && F.budget_pre.total_ms==31 && F.budget_pre.stale_incremental);
    assert(!fg_budget_reserve_work() && !F.budget.reservations && !F.budget.probes);
    reset();gap(20,4,34);assert(fg_budget_pre_admit() && F.budget_pre.newest_incremental_frame==3);
    reset();gap(20,4,35);baseline_unchanged(); /* Age33: no retained incremental sample. */
    reset();baseline_unchanged(); /* Missing real measurements. */
    reset();gap(20,-1,8);baseline_unchanged(); /* No incremental measurements. */
    reset();gap(20,4,8);F.budget_frame=12;baseline_unchanged(); /* Real older than4. */
    reset();gap(20,4,8);F.budget.frames[3%FG_BUDGET_FRAMES].incremental_ms=NAN;
    baseline_unchanged();
    reset();gap(20,4,8);F.budget.frames[8%FG_BUDGET_FRAMES].status=FG_BUDGET_UNAVAILABLE;
    baseline_unchanged();
    reset();gap(20,4,8);F.budget.cooldown_until=12;baseline_unchanged();
    reset();gap(20,4,8);F.budget.last_reserved=9;baseline_unchanged();
    reset();gap(20,4,7);interval(&F.budget,8,31,-1);F.budget_frame=8;baseline_unchanged();
    reset();gap(20,4,7);interval(&F.budget,8,20,4);F.budget_frame=8;baseline_unchanged();

    /* Existing strict override, non-interpolating and LSFG shortcuts remain first. */
    reset();F.budget_override=1;assert(fg_budget_pre_admit() && fg_budget_reserve_work() && !api_reads);
    reset();interpolating=0;assert(fg_budget_pre_admit() && fg_budget_reserve_work() && !api_reads);
    reset();gap(20,4,8);lsfg=1;
    fg_budget_decision expected=fg_budget_lsfg_admit(&F.budget,9);
    assert(fg_budget_pre_admit()==(expected.status==FG_BUDGET_ACCEPT) && !api_reads);
    assert(!memcmp(&expected,&F.budget_pre,sizeof expected));
    reset();gap(20,4,8);atomic_store(&vk_fg_terminal_owned_active,1);env.prepared="1";
    assert(fg_budget_pre_admit() && fg_adaptive_budget_selected() && !api_reads);
    assert(F.budget_pre.stale_incremental); /* Prepared opt-in keeps its own semantics. */
    assert(status_lines==1 && !locked);
    puts("fixed4 measured-window: passed");return 0;
}
'''


if __name__ == '__main__':
    unittest.main()
