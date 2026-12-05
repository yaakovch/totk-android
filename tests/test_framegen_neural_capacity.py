"""Execute production pool selection/allocation against a bounded ownership overlap.

Scalar transaction ownership, not Android callback timing or a device FPS claim.
No GPU/compositor-owned picture is made free to satisfy the extra allocation.
"""
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest

from tests.test_framegen_adaptive_publication import function

ROOT = Path(__file__).resolve().parents[1]
GFX = ROOT / 'games/totk/android/gfx'


class NeuralCapacity(unittest.TestCase):
    def test_actual_pool_and_allocator_preserve_nine_disjoint_owners(self):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            self.skipTest('A C compiler is required')
        source = (GFX / 'vk_draw.c').read_text()
        startup = source[source.index('        const char *e = getenv("TOTK_PRESENT_BUFFERS");'):]
        startup = startup[:startup.index('        if (g_pres_active != VK_PRESENT_SLOT_DEFAULT_BUFFERS)')]
        generate = source[source.index('static void present_generated('):]
        allocation = generate[generate.index('    int i = -1;'):generate.index('    int output_ok = 1;')]
        flight = (GFX / 'vk_present_fence.h').read_text()
        capacity = re.search(r'enum \{ VK_PRESENT_FLIGHT_CAPACITY = \d+ \};', flight).group()
        helpers = '\n'.join(function(flight, name) for name in (
            'vk_present_flight_next', 'vk_present_flight_submit', 'vk_present_flight_retire'))
        release = function((GFX / 'vk_present_retire.h').read_text(), 'vk_present_retire_release_result')
        probe = PRELUDE + capacity + '\n' + helpers + '\n' + release
        probe += '\nstatic void configure_pool(void) {\n' + startup + '\n}\n'
        probe += '\nstatic int claim(const pres_buf *real) {\n' + allocation + r'''
    if (i>=0) atomic_store(&g_pres[i].busy,1);
    return i;
}
'''
        probe += MAIN
        with tempfile.TemporaryDirectory(prefix='neural-capacity-') as directory:
            path = Path(directory)
            (path / 'probe.c').write_text(probe)
            built = subprocess.run([*compiler, '-std=c11', '-Wall', '-Wextra', '-Werror',
                                    '-I', str(GFX), str(path / 'probe.c'), '-o', str(path / 'probe')],
                                   capture_output=True, text=True, timeout=60)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            run = subprocess.run([str(path / 'probe')], capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn('bounded neural capacity: passed', run.stdout)


PRELUDE = r'''
#include <assert.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "vk_present_slots.h"
#include "framegen_neural_present.h"
typedef struct { _Atomic int busy; } pres_buf;
static pres_buf g_pres[VK_PRESENT_SLOT_CAPACITY];
static int g_pres_active;
static int neural,interpolating,locked,adaptive,scene;
static unsigned lead,children,output_hz;
static const char *requested,*slack;
static const char *fixture_getenv(const char *key) {
    return !strcmp(key,"TOTK_PRESENT_BUFFERS") ? requested :
        !strcmp(key,"TOTK_ACQUIRE_SLACK") ? slack : NULL;
}
#define getenv fixture_getenv
static int vk_scene_scale_enabled(void) { return scene; }
static int vk_scene_scale_fsr(void) { return scene; }
static int vk_fg_interpolating(void) { return interpolating; }
static int vk_fg_locked(void) { return locked; }
static int vk_fg_adaptive(void) { return adaptive; }
static int vk_fg_neural_requested(void) { return neural; }
static unsigned vk_fg_lead_refreshes(void) { return lead; }
static unsigned runtime_fps_adaptive_output_hz(void) { return output_hz; }
static unsigned runtime_fps_adaptive_max_children(void) { return children; }
typedef struct { unsigned head,count; } vk_present_flight;
'''

MAIN = r'''
static void profile(unsigned outputs,int engine,unsigned extra_scene) {
    neural=engine;interpolating=1;locked=0;adaptive=1;scene=(int)extra_scene;
    children=outputs;lead=outputs==1 ? 1 : 2;output_hz=(outputs+1)*30;
    requested=slack=NULL;configure_pool();
}
static void profiles(void) {
    assert(VK_PRESENT_SLOT_CAPACITY==9 && VK_PRESENT_FLIGHT_CAPACITY==2);
    for (unsigned outputs=1;outputs<=3;outputs++) {
        for (unsigned fsr=0;fsr<=1;fsr++) {
            profile(outputs,0,fsr); /* predictive QCOM unchanged */
            unsigned ordinary=vk_present_slots_buffers(1,lead,3,fsr);
            assert((unsigned)g_pres_active==ordinary);
            for (int engine=1;engine<=2;engine++) { /* selected LSFG or MAKO */
                profile(outputs,engine,fsr);
                unsigned needed=6+outputs;
                assert((unsigned)g_pres_active==(ordinary>needed ? ordinary : needed));
                assert(g_pres_active<=VK_PRESENT_SLOT_CAPACITY);
            }
        }
    }
    /* Adaptive may request four children, but the neural model policy caps the
     * actual burst at three. The physical pool never grows beyond nine. */
    profile(4,1,0);lead=1;output_hz=120;configure_pool();
    assert(g_pres_active==9);
    for (unsigned count=0;count<=9;count++) {
        assert(vk_present_neural_buffers(9,count)==9);
        assert(vk_present_neural_buffers(7,count)<=9);
    }
    assert(vk_present_neural_buffers(7,0)==7);
    /* Native and Original camera profiles retain all old sizing choices. */
    neural=adaptive=scene=0;output_hz=0;requested=slack=NULL;
    for (interpolating=0;interpolating<=1;interpolating++) {
        for (locked=0;locked<=1;locked++) {
            for (lead=0;lead<=2;lead++) {
                for (scene=0;scene<=1;scene++) {
                    configure_pool();
                    assert((unsigned)g_pres_active==vk_present_slots_buffers(interpolating,
                        locked ? lead : 0,3,scene));
                }
            }
        }
    }
    interpolating=locked=scene=0;requested="4";configure_pool();
    assert(g_pres_active==4);
}
/* Two applied transactions have distinct PREVIOUS buffers and one CURRENT.
 * Presenter can already own another dequeued child while both contexts are
 * busy. During that overlap, the producer releases the prior retained real,
 * holds the new real, then records this pair's three generated children. */
static void overlap(unsigned capacity,int retained,unsigned expected_children) {
    memset(g_pres,0,sizeof g_pres);g_pres_active=(int)capacity;
    vk_present_flight flight={0};
    int previous[2],current=claim(NULL);
    assert(current>=0);
    for (unsigned tx=0;tx<2;tx++) {
        previous[tx]=current;current=claim(NULL);assert(current>=0);
        assert(vk_present_flight_submit(&flight,(unsigned)vk_present_flight_next(&flight)));
    }
    assert(vk_present_flight_next(&flight)<0); /* transaction bound still two */
    int presenting=claim(NULL);assert(presenting>=0);
    int older=claim(NULL);assert(older>=0);
    fg_neural_retention pair={.held=-1};int newer=-1;
    if (retained) {
        assert(fg_neural_retain(&pair,older,10,7,3,1).release<0);
        newer=claim(NULL);assert(newer>=0);
        fg_neural_pair release=fg_neural_retain(&pair,newer,11,7,3,1);
        assert(release.release==older && release.interpolate && pair.held==newer);
    }
    unsigned generated=0;
    for (unsigned child=0;child<3;child++) generated+=claim(&g_pres[older])>=0;
    assert(generated==expected_children);
    assert(claim(&g_pres[older])<0); /* no silent reuse or unbounded overflow */
    assert(atomic_load(&g_pres[current].busy) && atomic_load(&g_pres[presenting].busy));
    assert(atomic_load(&g_pres[previous[0]].busy) && atomic_load(&g_pres[previous[1]].busy));
    assert(atomic_load(&g_pres[older].busy));
    if (retained) assert(atomic_load(&g_pres[newer].busy));
    /* Even an unusually early parent release cannot recycle the real whose
     * immutable metadata the producer is still using for these children. */
    atomic_store(&g_pres[older].busy,0);
    assert(claim(&g_pres[older])<0);atomic_store(&g_pres[older].busy,1);
    _Atomic int fallback=0;
    vk_present_retire_release_result(0,&g_pres[previous[0]].busy,&fallback);
    assert(atomic_load(&fallback) && claim(&g_pres[older])<0);
    vk_present_retire_release_result(1,&g_pres[previous[0]].busy,&fallback);
    assert(vk_present_flight_retire(&flight,flight.head));
    assert(claim(&g_pres[older])==previous[0]); /* only observed PREVIOUS release */
    assert(atomic_load(&g_pres[current].busy) && atomic_load(&g_pres[previous[1]].busy));
    if (retained) {
        assert(fg_neural_leave(&pair)==newer && pair.held<0);
        assert(atomic_load(&g_pres[newer].busy)); /* leave still requires retirement */
    }
}
int main(void) {
    profiles();
    overlap(8,0,3); /* QCOM: no extra held endpoint; all three children fit. */
    overlap(8,1,2); /* Old neural pool loses a child in the identical overlap. */
    profile(3,1,0);overlap((unsigned)g_pres_active,1,3);
    profile(3,2,0);overlap((unsigned)g_pres_active,1,3);
    puts("bounded neural capacity: passed");
}
'''
