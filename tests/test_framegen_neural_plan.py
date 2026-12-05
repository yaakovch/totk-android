"""Exercise production neural count credit, qualification and presenter scope.

These CPU fixtures use exact integer guest-present intervals. They establish
count-policy invariants, not Android pacing, GPU success or physical scanout.
"""
from pathlib import Path
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest

from tests.test_framegen_adaptive_desired import production_function

ROOT = Path(__file__).resolve().parents[1]
GFX = ROOT / 'games/totk/android/gfx'


class NeuralCountPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            raise unittest.SkipTest('A C compiler is required')
        cls.temp = tempfile.TemporaryDirectory(prefix='neural-count-plan-')
        cls.addClassCleanup(cls.temp.cleanup)
        directory = Path(cls.temp.name)
        helper = production_function((GFX / 'vk_draw.c').read_text(), 'pres_adaptive_count_plan')
        source = directory / 'probe.c'
        source.write_text(PRELUDE + helper + CASES)
        cls.probe = directory / 'probe'
        built = subprocess.run([
            *compiler, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
            '-I', str(GFX), str(source), '-lm', '-o', str(cls.probe)
        ], capture_output=True, text=True, timeout=60)
        if built.returncode:
            raise AssertionError(built.stdout + built.stderr)

    def run_case(self, case):
        result = subprocess.run([str(self.probe), case], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('passed', result.stdout)
        return result.stdout

    def test_isolated_short_intervals_preserve_qualified_evidence(self):
        self.run_case('jitter')

    def test_adversarial_bursts_repay_all_negative_credit(self):
        self.run_case('debt')

    def test_sustained_fast_input_requalifies_without_catchup(self):
        self.run_case('transition')

    def test_epoch_clock_gap_wrap_and_policy_mode_reset(self):
        self.run_case('reset')

    def test_negative_accumulation_overflow_latches_closed(self):
        self.run_case('overflow')

    def test_integer_ledger_across_targets_clocks_and_random_intervals(self):
        self.run_case('ledger')

    def test_presenter_selects_only_explicit_neural_adaptive(self):
        self.run_case('scope')
        source = (GFX / 'vk_draw.c').read_text()
        # The selector receives the profile count before the independent GPU
        # cap can reduce Adaptive to a one/two/three-child plan.
        profile = source.index('unsigned max_children=runtime_fps_adaptive_max_children();')
        plan = source.index('unsigned planned=pres_adaptive_count_plan(', profile)
        admission = source.index('planned=vk_fg_neural_budget_children(planned)', plan)
        slots = source.index('planned=fg_output_timeline_children', admission)
        self.assertLess(profile, plan)
        self.assertLess(plan, admission)
        self.assertLess(admission, slots)

    def test_diagnostic_reports_measured_jitter_once_per_300_presents(self):
        self.run_case('diagnostic')


PRELUDE = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "framegen_adaptive_plan.h"
static fg_adaptive_plan g_adaptive_plan;
static unsigned log_calls;
static char logs[4][1600];
static void log_status(const char *format,...) {
    assert(log_calls<4);
    va_list args; va_start(args,format);
    vsnprintf(logs[log_calls++],sizeof logs[0],format,args);
    va_end(args);
}
#define FG_STATUS_LOG(...) log_status(__VA_ARGS__)
'''

CASES = r'''
static const uint64_t refresh=8398002,normal=16804004,start=1000000000;
static __int128 balance(const fg_adaptive_plan *p) {
    assert(!p->debt_ns || !p->credit_ns);
    return (__int128)p->credit_ns-(__int128)p->debt_ns;
}
/* Independent wide-integer accounting oracle: EMA/ceilings never earn credit.
 * Every whole positive grant is spent, even when qualification/horizon refuses
 * it; the exact negative balance persists until an explicit policy boundary. */
static unsigned exact_step(fg_adaptive_plan *p,uint64_t *now,uint64_t dt,
        uint64_t clock,unsigned target) {
    uint64_t period=fg_output_period(target,clock);
    assert(p->last_present_ns==*now && p->retain_short_intervals && dt &&
        dt<=FG_ADAPTIVE_MAX_INTERVAL_NS && p->debt_ns!=UINT64_MAX);
    __int128 earned=balance(p)+(__int128)dt-period;
    unsigned raw=earned>0 ? (unsigned)(earned/period) : 0;
    __int128 expected=earned-(__int128)raw*period;
    *now+=dt;
    unsigned count=fg_adaptive_plan_outputs_neural(p,*now,clock,FG_ADAPTIVE_ACTIVE,target);
    assert(balance(p)==expected && p->credit_ns<period);
    assert(count<=raw && count<=p->ceiling && count<=FG_ADAPTIVE_PLAN_CAPACITY);
    assert(count<=(dt-1)/clock);
    return count;
}
static void seed(fg_adaptive_plan *p,uint64_t *now) {
    *p=(fg_adaptive_plan){0}; *now=start;
    assert(!fg_adaptive_plan_outputs_neural(p,*now,refresh,FG_ADAPTIVE_ACTIVE,73));
    for(unsigned i=0;i<120;i++) exact_step(p,now,normal,refresh,73);
    assert(p->ceiling==1 && p->samples==FG_ADAPTIVE_PLAN_MIN_SAMPLES);
}
static void assert_reset(const fg_adaptive_plan *p) {
    assert(!p->last_present_ns && !p->refresh_ns && !p->up_since_ns &&
        !p->credit_ns && !p->debt_ns && !p->output_period_ns && !p->interval_ns &&
        !p->samples && !p->ceiling && !p->up_floor && !p->down_reads &&
        !p->retain_short_intervals);
}
static void jitter(void) {
    unsigned totals[2][2]={{0}},old_resets=0;
    for(unsigned variant=0;variant<2;variant++) {
        fg_adaptive_plan old={0},neural={0}; uint64_t now=start,legacy_now=start;
        fg_adaptive_plan_outputs_target(&old,now,refresh,FG_ADAPTIVE_ACTIVE,73);
        fg_adaptive_plan_outputs_neural(&neural,now,refresh,FG_ADAPTIVE_ACTIVE,73);
        unsigned last=0,largest=0;
        for(unsigned i=1;i<=1200;i++) {
            uint64_t dt=variant && i%90==0 ? 13000000 :
                variant && i%90==1 && i>1 ? 2*normal-13000000 : normal;
            legacy_now+=dt;
            unsigned a=fg_adaptive_plan_outputs_target(&old,legacy_now,refresh,FG_ADAPTIVE_ACTIVE,73);
            unsigned b=exact_step(&neural,&now,dt,refresh,73);
            totals[variant][0]+=a; totals[variant][1]+=b;
            if(variant && i%90==0) {
                assert(!old.ceiling && !old.samples); old_resets++;
                assert(neural.ceiling==1 && neural.samples==FG_ADAPTIVE_PLAN_MIN_SAMPLES);
            }
            if(b) {if(last && i-last>largest)largest=i-last;last=i;}
        }
        assert(largest<=6);
    }
    assert(totals[0][0]==266 && totals[0][1]==266);
    assert(totals[1][0]==183 && totals[1][1]==266 && old_resets==13);
    puts("jitter passed: stable266/266; jitter legacy183/neural266; no renewed warmup");
}
static void debt(void) {
    fg_adaptive_plan p; uint64_t now; seed(&p,&now);
    unsigned generated=0;
    for(unsigned i=0;i<20000;i++) generated+=exact_step(&p,&now,i%2?21000000:1000000,refresh,73);
    assert(!generated && !p.ceiling && p.debt_ns>UINT64_C(50000000000));
    /* Exact crossing from debt to positive remainder earns nothing until a
     * whole target period is available. No rounding, debt cap or reset. */
    uint64_t period=fg_output_period(73,refresh);
    p.credit_ns=0; p.debt_ns=2000000;
    assert(!fg_adaptive_plan_charge_neural(&p,period+1000000,period));
    assert(p.debt_ns==1000000 && !p.credit_ns);
    assert(!fg_adaptive_plan_charge_neural(&p,period+1000000,period));
    assert(!p.debt_ns && !p.credit_ns);
    assert(!fg_adaptive_plan_charge_neural(&p,period+period-1,period));
    assert(!p.debt_ns && p.credit_ns==period-1);
    assert(fg_adaptive_plan_charge_neural(&p,period+1,period)==1);
    assert(!p.debt_ns && !p.credit_ns);
    puts("debt passed: 20,000 adversarial1ms/21ms intervals grant zero; exact debt crossings");
}
static void transition(void) {
    for(unsigned long_run=0;long_run<2;long_run++) {
        fg_adaptive_plan p; uint64_t now; seed(&p,&now);
        unsigned faster=long_run?120:12;
        for(unsigned i=0;i<faster;i++) assert(!exact_step(&p,&now,long_run?12000000:8400000,refresh,73));
        assert(!p.ceiling && p.samples==FG_ADAPTIVE_PLAN_MIN_SAMPLES && p.debt_ns);
        uint64_t period=fg_output_period(73,refresh),surplus=normal-period;
        unsigned repay=(unsigned)((p.debt_ns+period+surplus-1)/surplus);
        unsigned first=0,qualified=0;
        uint64_t resumed=now,up_started=0;
        for(unsigned i=1;i<=150;i++) {
            unsigned count=exact_step(&p,&now,normal,refresh,73);
            if(!up_started && p.up_since_ns) up_started=p.up_since_ns;
            if(!qualified && p.ceiling) {
                qualified=i;
                assert(up_started && now-up_started>=FG_ADAPTIVE_PLAN_UP_NS);
            }
            if(count) {assert(i>=repay && qualified);if(!first)first=i;}
            assert(count<=1); /* No saved grants become a catch-up burst. */
        }
        assert(first && qualified && first>=repay && first>=qualified);
        if(long_run) assert(first==70 && first==repay);
        else assert(first==38 && first>repay && first*normal>=FG_ADAPTIVE_PLAN_UP_NS);
        assert(now-resumed==150*normal);
    }
    puts("transition passed: sustained fast input requalifies and repays all debt without a burst");
}
static void reset(void) {
    fg_adaptive_plan p; uint64_t now;
    for(unsigned state=0;state<FG_ADAPTIVE_REASONS;state++) if(state!=FG_ADAPTIVE_ACTIVE) {
        seed(&p,&now); p.credit_ns=0; p.debt_ns=123456789;
        assert(!fg_adaptive_plan_outputs_neural(&p,now+normal,refresh,state,73)); assert_reset(&p);
    }
    seed(&p,&now); p.credit_ns=0; p.debt_ns=123456789;
    assert(!fg_adaptive_plan_outputs_neural(&p,now+normal,refresh,FG_ADAPTIVE_ACTIVE,74));
    assert(!p.samples && !p.ceiling && !p.credit_ns && !p.debt_ns && p.retain_short_intervals);
    seed(&p,&now); p.credit_ns=0; p.debt_ns=123456789;
    assert(!fg_adaptive_plan_outputs_neural(&p,now+normal,refresh+1,FG_ADAPTIVE_ACTIVE,73));
    assert(!p.samples && !p.ceiling && !p.credit_ns && !p.debt_ns);
    seed(&p,&now); p.credit_ns=0; p.debt_ns=123456789;
    assert(!fg_adaptive_plan_outputs_target(&p,now+normal,refresh,FG_ADAPTIVE_ACTIVE,73));
    assert(!p.samples && !p.credit_ns && !p.debt_ns && !p.retain_short_intervals);
    assert(!fg_adaptive_plan_outputs_neural(&p,now+2*normal,refresh,FG_ADAPTIVE_ACTIVE,73));
    assert(!p.samples && !p.credit_ns && !p.debt_ns && p.retain_short_intervals);
    for(unsigned failure=0;failure<6;failure++) {
        seed(&p,&now); p.credit_ns=0; p.debt_ns=123456789;
        uint64_t anchor=failure==0?0:failure==1?now:failure==2?now-1:
            failure==3?now+FG_ADAPTIVE_MAX_INTERVAL_NS+1:now+normal;
        assert(!fg_adaptive_plan_outputs_neural(&p,anchor,failure==4?11111111:refresh,
            FG_ADAPTIVE_ACTIVE,failure==5?121:73)); assert_reset(&p);
    }
    p=(fg_adaptive_plan){0};
    assert(!fg_adaptive_plan_outputs_neural(&p,UINT64_MAX-7,refresh,FG_ADAPTIVE_ACTIVE,73));
    p.debt_ns=123456789;
    assert(!fg_adaptive_plan_outputs_neural(&p,5,refresh,FG_ADAPTIVE_ACTIVE,73)); assert_reset(&p);
    puts("reset passed: state/epoch, target, clock, gap, reverse, UINT64 wrap and policy identity");
}
static void overflow(void) {
    fg_adaptive_plan p; uint64_t now; seed(&p,&now);
    uint64_t period=fg_output_period(73,refresh);
    p.credit_ns=0; p.debt_ns=UINT64_MAX-5;
    now+=period-10;
    assert(!fg_adaptive_plan_outputs_neural(&p,now,refresh,FG_ADAPTIVE_ACTIVE,73));
    assert(p.debt_ns==UINT64_MAX && !p.credit_ns);
    for(unsigned i=0;i<10000;i++) {
        now+=40000000;
        assert(!fg_adaptive_plan_outputs_neural(&p,now,refresh,FG_ADAPTIVE_ACTIVE,73));
        assert(p.debt_ns==UINT64_MAX && !p.credit_ns);
    }
    assert(!fg_adaptive_plan_outputs_neural(&p,now+normal,refresh,FG_ADAPTIVE_SCENE,73));
    assert_reset(&p);
    now+=2*normal;
    fg_adaptive_plan_outputs_neural(&p,now,refresh,FG_ADAPTIVE_ACTIVE,73);
    unsigned generated=0;
    for(unsigned i=0;i<120;i++) generated+=exact_step(&p,&now,normal,refresh,73);
    assert(generated);
    puts("overflow passed: debt overflow stays closed until an ordinary reset");
}
static void ledger(void) {
    uint32_t random=0x673ab119;
    for(unsigned physical=60;physical<=120;physical+=60) for(unsigned target=30;target<=120;target++) {
        fg_adaptive_plan p={0}; uint64_t now=start,clock=physical==60?16666667:refresh;
        fg_adaptive_plan_outputs_neural(&p,now,clock,FG_ADAPTIVE_ACTIVE,target);
        for(unsigned i=0;i<3000;i++) {
            random=random*1664525u+1013904223u;
            uint64_t dt=1+random%40000000u;
            exact_step(&p,&now,dt,clock,target);
        }
    }
    puts("ledger passed: 546,000 intervals across targets30..120 and both physical clocks");
}
static void scope(void) {
    for(unsigned neural=0;neural<=1;neural++) for(unsigned children=1;children<=4;children++) {
        for(unsigned explicit_target=0;explicit_target<=1;explicit_target++) {
            g_adaptive_plan=(fg_adaptive_plan){0};
            unsigned target=explicit_target?73:0;
            unsigned expected=neural && children==4 && explicit_target;
            assert(!pres_adaptive_count_plan(start,refresh,FG_ADAPTIVE_ACTIVE,target,children,(int)neural));
            assert(g_adaptive_plan.retain_short_intervals==expected);
            uint64_t now=start;
            for(unsigned i=0;i<120;i++) {
                now+=normal; pres_adaptive_count_plan(now,refresh,FG_ADAPTIVE_ACTIVE,target,children,(int)neural);
            }
            if(explicit_target) {
                pres_adaptive_count_plan(now+13000000,refresh,FG_ADAPTIVE_ACTIVE,target,children,(int)neural);
                assert((g_adaptive_plan.ceiling!=0)==(expected!=0));
                assert((g_adaptive_plan.samples!=0)==(expected!=0));
            }
        }
    }
    assert(!log_calls); /* Only122 observations select the new policy. */
    puts("scope passed: only explicit neural Adaptive retains short-interval evidence");
}
static void diagnostic(void) {
    uint64_t now=start;
    for(unsigned i=0;i<900;i++) {
        if(i) now+=i%90==0?13000000:i%90==1&&i>1?2*normal-13000000:normal;
        pres_adaptive_count_plan(now,refresh,FG_ADAPTIVE_ACTIVE,73,4,1);
        assert(log_calls==(i+1)/300);
    }
    assert(log_calls==3);
    for(unsigned i=0;i<3;i++) {
        assert(strstr(logs[i],"[framegen-neural-count]") && strstr(logs[i],"short=3 retained-short=3"));
        assert(strstr(logs[i],"qualification-drops=0") && strstr(logs[i],"overflow=0"));
        assert(strstr(logs[i],"interval-range-ms=13.000..20.608"));
    }
    assert(strstr(logs[0],"sampled=299") && strstr(logs[0],"boundaries=1"));
    assert(strstr(logs[1],"sampled=300") && strstr(logs[1],"boundaries=0"));
    puts("diagnostic passed: three aggregate reports for900 observations, actual short intervals retained");
}
int main(int argc,char **argv) {
    assert(argc==2);
    if(!strcmp(argv[1],"jitter"))jitter();
    else if(!strcmp(argv[1],"debt"))debt();
    else if(!strcmp(argv[1],"transition"))transition();
    else if(!strcmp(argv[1],"reset"))reset();
    else if(!strcmp(argv[1],"overflow"))overflow();
    else if(!strcmp(argv[1],"ledger"))ledger();
    else if(!strcmp(argv[1],"scope"))scope();
    else if(!strcmp(argv[1],"diagnostic"))diagnostic();
    else abort();
    return 0;
}
'''
