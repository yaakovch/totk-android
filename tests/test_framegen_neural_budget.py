"""Execute neural child admission with exact synthetic Vulkan ticket receipts.

CPU fixtures exercise production policy and presenter entry points. Timings are
injected measurements, not Android GPU benchmarks or physical scanout claims.
"""
from pathlib import Path
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest

from tests.test_framegen_adaptive_desired import production_function

ROOT = Path(__file__).resolve().parents[1]
GFX = ROOT / 'games/totk/android/gfx'


class NeuralBudget(unittest.TestCase):
    def compile_run(self, source, expected):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            self.skipTest('A C compiler is required')
        with tempfile.TemporaryDirectory(prefix='neural-budget-') as directory:
            path = Path(directory)
            (path / 'probe.c').write_text(source)
            built = subprocess.run([*compiler, '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror',
                                    '-I', str(GFX), str(path / 'probe.c'), '-lm', '-o', str(path / 'probe')],
                                   capture_output=True, text=True, timeout=60)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            result = subprocess.run([str(path / 'probe')], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(expected, result.stdout)

    def test_measured_counts_classes_missing_data_and_actual_completion(self):
        self.compile_run(POLICY, 'neural count admission: passed')

    def test_renderer_entry_points_and_neural_only_scope(self):
        source = (GFX / 'vk_framegen.c').read_text()
        # Give public entry points internal linkage in this isolated executable;
        # their complete production bodies are compiled without substitution.
        source = re.sub(r'^(unsigned|void) (vk_fg_neural_budget_\w+)\(', r'static \1 \2(', source, flags=re.M)
        functions = ''.join(production_function(source, name) for name in (
            'vk_fg_neural_budget_children', 'vk_fg_neural_budget_submitted',
            'fg_budget_pre_admit', 'fg_budget_reserve_work'))
        self.compile_run(INTEGRATION + functions + INTEGRATION_MAIN, 'neural renderer admission: passed')

    def test_presenter_caps_before_phase_selection_and_charges_exact_submits(self):
        source = (GFX / 'vk_draw.c').read_text()
        plan = source.index('planned=vk_fg_neural_budget_children(planned)')
        timeline = source.index('planned=fg_output_timeline_children', plan)
        loop = source.index('for (unsigned n=0;n<planned', timeline)
        closure = source.index('vk_fg_neural_pair_end()', loop)
        self.assertLess(plan, timeline)
        self.assertLess(timeline, loop)
        self.assertLess(loop, closure)
        child = production_function(source, 'present_generated')
        start = child.index('neural_first_ticket=mtl_last_fence()+1')
        record = child.index('vk_fg_generate_phase', start)
        submit = child.index('b->fence=vk_submit_now()', record)
        receipt = child.index('vk_fg_neural_budget_submitted', submit)
        self.assertLess(start, record)
        self.assertLess(record, submit)
        self.assertLess(submit, receipt)
        self.assertIn('vk_fg_neural_analysis_fresh((unsigned)i)', child[receipt:])


POLICY = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "framegen_budget_neural.h"
#include "framegen_budget_external.h"
#include "framegen_output_timeline.h"
typedef struct { fg_budget_policy p; fg_neural_budget_policy n; } fixture;
static void real_only(fixture *f,double real,int valid) {
    uint64_t frame=f->p.last_frame+1,ticket=f->p.last_ticket+1;
    fg_budget_sample(&f->p,ticket,real,valid); fg_budget_seal(&f->p,frame,ticket);
    fg_neural_budget_audit(&f->p,&f->n);
}
static void seed(fixture *f,double real) {
    *f=(fixture){0}; real_only(f,real,1); real_only(f,real,1);
    assert(f->p.frames[2].status==FG_BUDGET_VALID);
}
static unsigned plan(fixture *f,unsigned requested,int reuse) {
    fg_budget_policy before=f->p;
    unsigned count=fg_neural_budget_plan(&f->p,&f->n,f->p.last_frame+1,requested,reuse);
    assert(!memcmp(&before,&f->p,sizeof before)); /* Queries reserve no GPU work. */
    return count;
}
/* Each child owns two exact submit tickets (model and presentation copy).
 * Classification and receipts precede sealing; timing can complete later. */
static uint64_t begin_group(fixture *f,double real,unsigned count,const int fresh[]) {
    uint64_t frame=f->p.last_frame+1,first=f->p.last_ticket+1;
    assert(count && count<=f->n.admitted && f->n.frame==frame);
    fg_budget_sample(&f->p,first,real,1);
    for (unsigned i=0;i<count;i++) {
        uint64_t ticket=first+1+2*i;
        assert(fg_neural_budget_can_start(&f->p,&f->n,frame));
        assert(fg_neural_budget_charge(&f->p,&f->n,frame,ticket,ticket+1,fresh[i]));
        fg_budget_synthetic(&f->p,ticket,ticket+1);
    }
    return first;
}
static void group(fixture *f,double real,unsigned count,const double cost[],const int fresh[]) {
    uint64_t frame=f->p.last_frame+1,first=begin_group(f,real,count,fresh);
    fg_neural_budget_audit(&f->p,&f->n);
    assert(!f->n.interval[frame%FG_BUDGET_FRAMES].audited); /* Unsealed is unknown. */
    fg_budget_seal(&f->p,frame,first+2*count);
    for (unsigned i=0;i<count;i++) {
        fg_neural_budget_audit(&f->p,&f->n);
        assert(!f->n.interval[frame%FG_BUDGET_FRAMES].audited);
        assert(fg_budget_native_completion_probe(&f->p,frame).state==VK_FG_COMPLETION_PENDING);
        fg_budget_sample(&f->p,first+1+2*i,cost[i]*.75,1);
        fg_budget_sample(&f->p,first+2+2*i,cost[i]*.25,1);
    }
    fg_neural_budget_audit(&f->p,&f->n);
    assert(f->n.interval[frame%FG_BUDGET_FRAMES].audited);
}
static void recovery(void) {
    fixture f; seed(&f,14.7);
    assert(plan(&f,99,1)==1 && f.n.requested==3 && f.n.decision.probe);
    assert(isnan(f.n.decision.incremental_ms) && isnan(f.n.decision.total_ms));
    for (int failed=0;failed<3;failed++) {
        assert(fg_neural_budget_can_start(&f.p,&f.n,3));
        assert(!fg_neural_budget_charge(&f.p,&f.n,3,0,4,1));
        assert(!f.p.probes && !f.p.reservations && !f.n.committed);
    }
    group(&f,14.7,1,(double[]){2},(int[]){1});
    assert(f.p.probes==1 && f.p.reservations==1 && f.p.last_probe==3);
    assert(plan(&f,99,1)==3); /* Unknown reused class is charged as fresh, not zero. */
    assert(f.n.reused_ms==2 && f.n.decision.total_ms==20.7);
    /* A current spike is allowed to fail the exact 30 ms completion guard.
     * The authenticated work is still a useful future cost observation. */
    group(&f,14.7,3,(double[]){6.2,6.2,6.2},(int[]){1,1,1});
    assert(f.n.interval[4].valid && f.n.interval[4].count==3);
    vk_fg_completion_probe actual=fg_budget_native_completion_probe(&f.p,4);
    assert(actual.state==VK_FG_COMPLETION_REFUSED && actual.reason==VK_FG_COMPLETION_OVERLOAD);
    assert(fabs(fg_budget_completed(&f.p,4).total_ms-33.3)<1e-9);
    assert(plan(&f,3,1)==2 && fabs(f.n.decision.total_ms-27.1)<1e-9);
    real_only(&f,20,1);
    assert(plan(&f,3,1)==1 && fabs(f.n.decision.total_ms-26.2)<1e-9);
    real_only(&f,30,1);
    assert(!plan(&f,3,1) && f.n.decision.reason==FG_BUDGET_REASON_REAL);
}
static void cached_classes(void) {
    fixture f; seed(&f,15);
    assert(plan(&f,3,1)==1); group(&f,15,1,(double[]){6},(int[]){1});
    assert(plan(&f,3,1)==2 && f.n.reused_ms==6);
    group(&f,15,2,(double[]){10,1},(int[]){1,0});
    assert(f.n.interval[4].fresh==1 && f.n.interval[4].reused==1);
    assert(plan(&f,3,1)==3 && f.n.decision.total_ms==27);
    assert(plan(&f,1,1)==1 && f.n.decision.total_ms==25); /* Never group average 5.5. */
    assert(plan(&f,3,0)==1 && f.n.decision.total_ms==25); /* LSFG always repeats analysis. */
    /* A measured cost inside the bounded window survives a short child gap;
     * this is a cost estimate, not another unknown probe every thirty ticks. */
    for (unsigned frame=5;frame<=35;frame++) real_only(&f,15,1);
    assert(plan(&f,3,1)==3 && f.n.decision.stale_incremental && !f.n.decision.probe);
    real_only(&f,15,1); /* The last measured child is now older than the window. */
    assert(plan(&f,3,1)==1 && f.n.decision.probe && isnan(f.n.decision.total_ms));
    f.p.last_probe=36;
    assert(!plan(&f,3,1) && f.n.decision.reason==FG_BUDGET_REASON_PROBE_RATE);
    assert(!fg_neural_budget_can_start(&f.p,&f.n,37));
}
static void refusal_and_failed_records(void) {
    fixture f; seed(&f,10);
    assert(plan(&f,3,1)==1);
    f.p.cooldown_until=5;
    assert(!fg_neural_budget_can_start(&f.p,&f.n,3)); /* Feedback after plan, before record. */
    assert(!plan(&f,3,1) && f.n.decision.reason==FG_BUDGET_REASON_FEEDBACK);
    f.p.cooldown_until=0;
    assert(plan(&f,3,1)==1); f.p.last_reserved=3;
    assert(!fg_neural_budget_can_start(&f.p,&f.n,3)); /* Another owner cannot spend the plan. */
    assert(!fg_neural_budget_charge(&f.p,&f.n,3,4,5,1));
    assert(!plan(&f,3,1) && f.n.decision.reason==FG_BUDGET_REASON_RESERVED);
    seed(&f,10); real_only(&f,10,0);
    assert(!plan(&f,3,1) && f.n.decision.status==FG_BUDGET_MISSING);
    seed(&f,10);
    assert(!fg_neural_budget_plan(&f.p,&f.n,7,3,1)); /* Real sample age five. */
    assert(!plan(&f,0,1) && !fg_neural_budget_can_start(&f.p,&f.n,3));
    seed(&f,10); assert(plan(&f,3,1)==1);
    uint64_t first=begin_group(&f,10,1,(int[]){1});
    assert(!fg_neural_budget_charge(&f.p,&f.n,3,first+1,first+2,1)); /* Duplicate. */
    assert(!fg_neural_budget_charge(&f.p,&f.n,3,first+3,first+4,0)); /* Unplanned sibling. */
    fg_budget_seal(&f.p,3,first+2);
    fg_budget_sample(&f.p,first+1,3,1);
    fg_neural_budget_audit(&f.p,&f.n);
    assert(!f.n.interval[3].audited && !f.n.interval[3].valid);
    fg_budget_sample(&f.p,first+2,1,0); /* Missing final copy timing. */
    fg_neural_budget_audit(&f.p,&f.n);
    assert(f.n.interval[3].audited && !f.n.interval[3].valid);
    assert(fg_budget_native_completion_probe(&f.p,3).state==VK_FG_COMPLETION_REFUSED);
    assert(!plan(&f,3,1)); /* Invalid newest real is never replaced by an older valid one. */
}
static void receipt_integrity(void) {
    /* Extra unreceipted work, even a zero-duration submit, must not authenticate
     * a false child count. Its actual timing remains in the ordinary budget. */
    for (unsigned extra=0;extra<2;extra++) {
        fixture f; seed(&f,10); assert(plan(&f,3,1)==1);
        uint64_t first=begin_group(&f,10,1,(int[]){1});
        fg_budget_synthetic(&f.p,first+3,first+3);
        fg_budget_sample(&f.p,first+1,3,1); fg_budget_sample(&f.p,first+2,1,1);
        fg_budget_sample(&f.p,first+3,extra?2:0,1);
        fg_budget_seal(&f.p,3,first+3); fg_neural_budget_audit(&f.p,&f.n);
        assert(f.p.frames[3].status==FG_BUDGET_VALID && !f.n.interval[3].valid);
        assert(fg_budget_completed(&f.p,3).total_ms==(extra?16:14));
        assert(!plan(&f,3,1) && f.n.decision.reason==FG_BUDGET_REASON_PROBE_RATE);
    }
    for (unsigned failure=0;failure<4;failure++) {
        fixture f; seed(&f,10); assert(plan(&f,3,1)==1);
        uint64_t first=begin_group(&f,10,1,(int[]){1});
        fg_budget_sample(&f.p,first+1,failure==0?0:3,1);
        fg_budget_sample(&f.p,first+2,failure==0?0:1,1);
        fg_budget_seal(&f.p,3,first+2);
        if (failure==1) f.n.interval[3].child[0].first=first; /* Includes a real ticket. */
        if (failure==2) f.n.interval[3].child[0].last=first+3; /* Outside the sealed interval. */
        if (failure==3) f.p.slots[(first+2)%FG_BUDGET_SLOTS].ticket+=FG_BUDGET_SLOTS;
        fg_neural_budget_audit(&f.p,&f.n);
        assert(f.n.interval[3].audited && !f.n.interval[3].valid);
        assert(!plan(&f,3,1));
    }
}
static void phases(void) {
    /* A budget-reduced group uses newly selected midpoint / third slots from
     * the same immutable real reservation, never the old 4x group's prefix. */
    runtime_present_timelines clock={.generation=7,.refresh_ns=8333333,.count=5};
    for (unsigned i=0;i<clock.count;i++) clock.entries[i]=(runtime_present_timeline_entry){
        .vsync_id=(int64_t)(100+i),.expected_ns=1000000000+i*clock.refresh_ns,
        .deadline_ns=999000000+i*clock.refresh_ns};
    fg_output_timeline_reservation real={clock.entries[0],0,7,clock.refresh_ns};
    runtime_present_timeline_entry child[FG_OUTPUT_TIMELINE_CHILDREN];
    assert(fg_output_timeline_children(&clock,&real,33333332,1,child)==1);
    assert(child[0].vsync_id==102);
    assert(fg_output_timeline_children(&clock,&real,33333332,2,child)==2);
    assert(child[0].vsync_id==101 && child[1].vsync_id==103);
    assert(fg_output_timeline_children(&clock,&real,33333332,3,child)==3);
    assert(child[0].vsync_id==101 && child[1].vsync_id==102 && child[2].vsync_id==103);
}
int main(void) {
    recovery(); cached_classes(); refusal_and_failed_records(); receipt_integrity(); phases();
    puts("neural count admission: passed");
}
'''

INTEGRATION = r'''
#include <assert.h>
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include "framegen_budget_neural.h"
#include "framegen_budget_lsfg.h"
#include "framegen_qcom_policy.h"
#include "framegen_dispatch_trace.h"
#define FG_OUTPUTS 9
enum { VK_FG_NEURAL_NONE,VK_FG_NEURAL_LSFG,VK_FG_NEURAL_MAKO };
static struct {
    int budget_override;
    fg_budget_policy budget; fg_neural_budget_policy neural_budget;
    fg_qcom_prepared_policy prepared_budget;
    fg_budget_decision budget_pre;
    uint64_t budget_frame,budget_pre_frame,budget_reserved_frame,output_budget_frame[FG_OUTPUTS];
    uint64_t budget_pre_skips[2],budget_skips,adaptive_budget_frames[FG_BUDGET_FRAMES];
    uint64_t adaptive_budget_reservations,adaptive_budget_admits,adaptive_budget_refusals;
} F;
static int engine,fg_stats_mu,locked,logs;
_Thread_local fg_dispatch_trace *vk_fg_dispatch_trace_current;
static int vk_fg_neural_requested(void) { return engine; }
static int vk_fg_interpolating(void) { return 1; }
static int vk_fg_adaptive(void) { return 1; }
static int vk_fg_lsfg_active(void) { return 0; }
static int fg_adaptive_budget(void) { return 0; }
static int fg_output_fixed4_budget(void) { return 0; }
static void fg_dispatch_budget_observe(void) {}
static int pthread_mutex_lock(int *mu) { assert(mu==&fg_stats_mu && !locked); locked=1; return 0; }
static int pthread_mutex_unlock(int *mu) { assert(mu==&fg_stats_mu && locked); locked=0; return 0; }
static void logging(const char *format,...) { assert(format && locked); ++logs; }
#define LOGV(...) logging(__VA_ARGS__)
#define FG_STATUS_LOG(...) logging(__VA_ARGS__)
'''

INTEGRATION_MAIN = r'''
static void interval(unsigned frame,double real) {
    uint64_t ticket=F.budget.last_ticket+1;
    fg_budget_sample(&F.budget,ticket,real,1); fg_budget_seal(&F.budget,frame,ticket);
    F.budget_frame=frame;
}
int main(void) {
    engine=VK_FG_NEURAL_MAKO; interval(1,10); interval(2,10);
    assert(vk_fg_neural_budget_children(4)==1 && logs);
    assert(fg_budget_pre_admit() && fg_budget_reserve_work());
    assert(!F.budget.probes && !F.budget.reservations); /* Failed recording consumes neither. */
    assert(fg_budget_pre_admit() && fg_budget_reserve_work());
    F.output_budget_frame[0]=3;
    vk_fg_neural_budget_submitted(0,4,5,1);
    assert(F.budget.probes==1 && F.budget.last_reserved==3 && F.budget_reserved_frame==3);
    assert(!fg_budget_pre_admit() && !fg_budget_reserve_work());
    assert(F.neural_budget.interval[3].child[0].first==4 && F.neural_budget.interval[3].child[0].last==5);
    vk_fg_neural_budget_submitted(0,4,5,1);
    assert(F.budget.invalid_interval && F.neural_budget.interval[3].count==1);
    F.budget_override=1;
    assert(vk_fg_neural_budget_children(4)==3 && fg_budget_pre_admit() && fg_budget_reserve_work());
    engine=VK_FG_NEURAL_LSFG; assert(vk_fg_neural_budget_children(99)==3);
    engine=VK_FG_NEURAL_NONE; assert(vk_fg_neural_budget_children(4)==4); /* Existing engine unaffected. */
    F.budget_override=0;
    memset(&F,0,sizeof F); interval(1,10); interval(2,10);
    fg_budget_policy ordinary=F.budget;
    fg_budget_decision expected=fg_budget_admit(&ordinary,3);
    assert(fg_budget_pre_admit()==(expected.status==FG_BUDGET_ACCEPT));
    assert(!memcmp(&expected,&F.budget_pre,sizeof expected));
    expected=fg_budget_reserve(&ordinary,3);
    assert(fg_budget_reserve_work()==(expected.status==FG_BUDGET_ACCEPT));
    assert(!memcmp(&ordinary,&F.budget,sizeof ordinary) && !locked);
    /* Sparse arbitrary targets alternate zero/one requests. Their diagnostic
     * must not write logcat on every request-count transition. */
    memset(&F,0,sizeof F); engine=VK_FG_NEURAL_MAKO; interval(1,10); interval(2,10);
    int before=logs;
    for (unsigned frame=3;frame<603;frame++) {
        unsigned requested=frame&1;
        assert(vk_fg_neural_budget_children(requested)==requested);
        interval(frame,10);
    }
    assert(logs-before<=3);
    /* Real material refusal/admission transitions are also rate bounded. */
    before=logs;
    for (unsigned frame=603;frame<903;frame++) {
        F.budget.cooldown_until=frame&1 ? frame+1 : 0;
        assert(vk_fg_neural_budget_children(1)==!(frame&1));
        interval(frame,10);
    }
    assert(logs-before<=11);
    puts("neural renderer admission: passed");
}
'''
