"""Execute production interpolation retention and complete-interval GPU budget.

Deterministic source identities/tickets, not Android display or GPU measurements.
The model tests separately execute the real MAKO shader and LSFG command code.
"""
from pathlib import Path
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GFX = ROOT / 'games/totk/android/gfx'


class NeuralPolicy(unittest.TestCase):
    def test_retained_source_order_and_all_sibling_costs(self):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            self.skipTest('A C compiler is required')
        with tempfile.TemporaryDirectory(prefix='neural-policy-') as directory:
            source = Path(directory) / 'probe.c'
            output = Path(directory) / 'probe'
            source.write_text(PROBE)
            built = subprocess.run([*compiler, '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror',
                                    '-I', str(GFX), str(source), '-lm', '-o', str(output)],
                                   capture_output=True, text=True, timeout=60)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            run = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn('neural retained order / complete budget: passed', run.stdout)


PROBE = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "framegen_neural_present.h"
#include "framegen_budget_external.h"
#include "framegen_adaptive.h"

static void order(void) {
    fg_neural_retention p={.held=-1};
    fg_neural_pair pair=fg_neural_retain(&p,2,10,7,3,1);
    assert(pair.release==-1 && !pair.interpolate && p.held==2);
    for (unsigned count=1;count<=3;count++) {
        int next=(int)(count+3),older=p.held;
        uint64_t frame=p.frame+1;
        pair=fg_neural_retain(&p,next,frame,7,3,1);
        assert(pair.release==older && pair.interpolate && p.held==next);
        /* Display old real t=0, increasing phases, then current real at t=1
         * when it becomes the next pair's old real. Never current then t<1. */
        fg_adaptive_policy phase={.state=FG_ADAPTIVE_ACTIVE,
            .previous={.sim_ns=100,.anchor_ns=1000000000},
            .current={.sim_ns=200,.anchor_ns=1033333332},.display_anchor_ns=2000000000};
        float last=0;
        for (unsigned n=1;n<=count;n++) {
            float t=-1;
            uint64_t target=phase.display_anchor_ns+(uint64_t)n*33333332/(count+1);
            assert(fg_adaptive_phase(&phase,target,1,&t));
            assert(t>last && t<1); last=t;
        }
    }
    int held=p.held;
    pair=fg_neural_retain(&p,0,p.frame+1,8,3,1);
    assert(pair.release==held && !pair.interpolate); /* cut/epoch */
    pair=fg_neural_retain(&p,1,p.frame+1,8,4,1);
    assert(pair.release==0 && !pair.interpolate); /* new window */
    pair=fg_neural_retain(&p,2,p.frame+2,8,4,1);
    assert(pair.release==1 && !pair.interpolate); /* skipped real */
    pair=fg_neural_retain(&p,3,p.frame+1,8,4,0);
    assert(pair.release==2 && !pair.interpolate); /* loading */
    assert(fg_neural_leave(&p)==3 && p.held==-1);
    assert(fg_neural_leave(&p)==-1); /* no double release */
}
static void seed(fg_budget_policy *p) {
    *p=(fg_budget_policy){0};
    fg_budget_sample(p,1,10,1); fg_budget_seal(p,1,1);
    fg_budget_sample(p,2,10,1); fg_budget_seal(p,2,2);
    assert(p->frames[2].status==FG_BUDGET_VALID);
}
static void budget(unsigned children,double each,int invalid) {
    fg_budget_policy p; seed(&p);
    fg_budget_sample(&p,3,18,1);
    fg_budget_synthetic(&p,4,3+children);
    vk_fg_completion_probe r=fg_budget_native_completion_probe(&p,3);
    assert(r.state==VK_FG_COMPLETION_PENDING && r.reason==VK_FG_COMPLETION_UNSEALED);
    fg_budget_seal(&p,3,3+children);
    fg_budget_policy saved=p;
    r=fg_budget_native_completion_probe(&p,3);
    assert(r.state==VK_FG_COMPLETION_PENDING && r.reason==VK_FG_COMPLETION_GPU_PENDING);
    assert(!memcmp(&p,&saved,sizeof p)); /* observation never mutates budget */
    for (unsigned n=1;n<=children;n++) {
        fg_budget_sample(&p,3+n,each,!(invalid && n==children));
        r=fg_budget_native_completion_probe(&p,3);
        if (n<children) assert(r.state==VK_FG_COMPLETION_PENDING);
    }
    if (invalid) assert(r.state==VK_FG_COMPLETION_REFUSED && r.reason==VK_FG_COMPLETION_INVALID);
    else if (18+each*children>FG_BUDGET_TARGET_MS)
        assert(r.state==VK_FG_COMPLETION_REFUSED && r.reason==VK_FG_COMPLETION_OVERLOAD);
    else assert(r.state==VK_FG_COMPLETION_READY);
    assert(fg_budget_native_completion_probe(&p,2+FG_BUDGET_FRAMES).state==VK_FG_COMPLETION_REFUSED);
}
int main(void) {
    order();
    for (unsigned children=1;children<=4;children++) {
        budget(children,2,0); budget(children,12.01/children,0); budget(children,2,1);
    }
    puts("neural retained order / complete budget: passed");
}
'''
