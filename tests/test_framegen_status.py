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

    def test_timestamp_observation_cannot_accept_a_refused_source(self):
        source = (GFX / 'vk_framegen.c').read_text()
        timestamp = source[source.index('static int fg_timestamp('):
                           source.index('static unsigned fg_profile_source_query(')]
        source_timestamp = source[source.index('static int fg_source_timestamp('):
                                  source.index('static int fg_scene_format(')]
        stubs = r'''
#include <assert.h>
#include <stdint.h>
#include <stdatomic.h>
#include <stddef.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <math.h>
#include "vk_submit_trace.h"
typedef int VkResult;
enum { VK_SUCCESS=0,VK_NOT_READY=1,VK_QUERY_RESULT_64_BIT=1,
    VK_QUERY_RESULT_WITH_AVAILABILITY_BIT=2,FG_SOURCES=4,FG_OUTPUTS=9 };
typedef struct {
    uint64_t captured_real_frame,capture_epoch,capture_ticket_predicted;
    uint64_t replay_begin_ticket_predicted,replay_end_ticket_predicted;
    uint64_t replay_begin_epoch,replay_end_epoch;
    uintptr_t replay_begin_cb,replay_end_cb;
    unsigned replay_begin_routed,replay_end_routed;
    int timed,prepared,transferred,ui_ready,replay_depth,real_ready,native_scene_ready;
    _Atomic int referenced;
} fg_source;
static struct { int queries; fg_source source[FG_SOURCES]; uint64_t output_budget_frame[FG_OUTPUTS]; } F;
static struct { int dev; unsigned timestamp_bits;
    struct { struct { double timestampPeriod; } limits; } props; } V;
static _Atomic int fg_suspended;
static int selected=1,fail_replay,original_reads,observation_reads;
static int refusal_logs,availability_logs,source_logs,receipt_logs;
static void test_log(const char *format,...) {
    char line[1024]; va_list args; va_start(args,format);
    vsnprintf(line,sizeof line,format,args); va_end(args);
    refusal_logs+=strstr(line,"[framegen-timestamp-refusal]")!=NULL;
    availability_logs+=strstr(line,"begin_available=1 end_available=1")!=NULL;
    source_logs+=strstr(line,"consumer=output source=1 output=3 capture_frame=744")!=NULL;
    receipt_logs+=strstr(line,"source=1 output_frame=744 begin_epoch=8 end_epoch=8 begin_ticket_predicted=8123 end_ticket_predicted=8123 same_logical_cb=1 begin_routed=1 end_routed=1")!=NULL;
}
#define FG_STATUS_LOG(...) test_log(__VA_ARGS__)
static int fg_status_selected(void) { return selected; }
int vk_submit_trace_read(unsigned source,uint64_t frame,uint64_t epoch,vk_submit_trace *out) {
    (void)source;(void)frame;(void)epoch;(void)out; return 0;
}
static int vk_fg_interpolating(void) { return 1; }
static void fg_suspend(const char *reason) { (void)reason; fg_suspended=1; }
static int fg_authority_timestamp(unsigned index,double *ms) {
    assert(index==1); *ms=.05; return 1;
}
static VkResult vkGetQueryPoolResults(int device,int pool,unsigned query,unsigned count,
        size_t size,void *data,size_t stride,unsigned flags) {
    (void)device;(void)pool; assert(count==2);
    uint64_t *values=data;
    if (flags&VK_QUERY_RESULT_WITH_AVAILABILITY_BIT) {
        assert(query==36 && size==4*sizeof(uint64_t) && stride==2*sizeof(uint64_t));
        observation_reads++;
        /* The diagnostic retry now succeeds. It is still not acceptance. */
        values[0]=1000; values[1]=1; values[2]=2000; values[3]=1;
        return VK_SUCCESS;
    }
    assert(size==2*sizeof(uint64_t) && stride==sizeof(uint64_t));
    original_reads++;
    if (fail_replay && query==36) return VK_NOT_READY;
    values[0]=1000; values[1]=2000; return VK_SUCCESS;
}
'''
        probe = r'''
int main(void) {
    V.timestamp_bits=64; V.props.limits.timestampPeriod=1;
    F.source[1]=(fg_source){.captured_real_frame=744,.capture_epoch=8,
        .capture_ticket_predicted=8123,.timed=1,.ui_ready=3,.referenced=3,
        .replay_begin_epoch=8,.replay_end_epoch=8,.replay_begin_ticket_predicted=8123,
        .replay_end_ticket_predicted=8123,.replay_begin_cb=55,.replay_end_cb=55,
        .replay_begin_routed=1,.replay_end_routed=1};
    F.output_budget_frame[3]=744;
    double ms=0;
    assert(fg_source_timestamp(1,&ms,"output",3));
    assert(fabs(ms-.052)<1e-9 && original_reads==2 && !observation_reads && !fg_suspended);
    fail_replay=1; original_reads=0;
    assert(!fg_source_timestamp(1,&ms,"output",3));
    assert(original_reads==2 && observation_reads==1 && fg_suspended);
    assert(refusal_logs==1 && availability_logs==1 && source_logs==1 && receipt_logs==1);
    /* Nonselected modes do not execute the diagnostic query. */
    selected=0; fg_suspended=0; original_reads=0;
    assert(!fg_timestamp(36,&ms));
    assert(original_reads==1 && observation_reads==1 && fg_suspended);
    puts("failure-only timestamp observation preserves refusal passed");
}
'''
        output = self.compile_run(stubs + timestamp + source_timestamp + probe)
        self.assertIn('failure-only timestamp observation preserves refusal passed', output)

    def test_submission_receipt_observes_actual_membership_and_reuse(self):
        source = (GFX / 'nvn_vk.c').read_text()
        start = source.index('static _Atomic int g_submit_trace_on;')
        functions = source[start:source.index('/* End bounded source submission receipts. */', start)]
        stubs = r'''
#include <assert.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "vk_submit_trace.h"
enum { RING=8 };
typedef int VkResult;
typedef uintptr_t VkCommandBuffer;
typedef struct { VkCommandBuffer commandBuffer; } VkCommandBufferSubmitInfo;
typedef struct {
    unsigned commandBufferInfoCount;
    const VkCommandBufferSubmitInfo *pCommandBufferInfos;
} VkSubmitInfo2;
typedef struct {
    VkCommandBuffer cb,*primary; uintptr_t fence;
    unsigned nprimary; uint64_t value;
} slot_t;
static slot_t g_ring[RING],*g_cur;
static pthread_mutex_t g_mu=PTHREAD_MUTEX_INITIALIZER;
static _Atomic uint64_t g_done;
static uint64_t g_reserved_fence,g_fence,pins[RING];
static uint64_t replay_until(unsigned slot) { return pins[slot]; }
'''
        probe = r'''
static void seal_queue(slot_t *slot,uint64_t ticket,const VkCommandBufferSubmitInfo *commands,unsigned count) {
    VkSubmitInfo2 info={.commandBufferInfoCount=count,.pCommandBufferInfos=commands};
    pthread_mutex_lock(&g_mu);
    slot->value=g_reserved_fence=ticket;
    submit_trace_seal(slot); submit_trace_queue(slot,&info,0); g_fence=ticket;
    pthread_mutex_unlock(&g_mu);
}
static void publish(slot_t *slot) {
    submit_trace_wait(slot);
    pthread_mutex_lock(&g_mu); g_done=slot->value; submit_trace_published(slot);
    pthread_mutex_unlock(&g_mu);
}
int main(void) {
    vk_submit_trace result={.frame=999};
    submit_trace_reset(&g_ring[0]); submit_trace_wait(&g_ring[0]);
    assert(!g_submit_trace_generation[0] && !vk_submit_trace_read(0,0,0,&result));
    assert(result.frame==999);
    VkCommandBuffer primaries[]={11,22,33};
    VkCommandBufferSubmitInfo commands[]={{5},{11},{22},{33}};
    slot_t *slot=g_cur=&g_ring[2];
    *slot=(slot_t){.cb=33,.primary=primaries,.nprimary=3,.fence=77};
    g_reserved_fence=100;
    /* The endpoint is in a middle primary, not the last current CB. */
    vk_submit_trace_watch(1,550,191,22);
    pins[2]=UINT64_MAX;
    seal_queue(slot,101,commands,4); publish(slot);
    assert(vk_submit_trace_read(1,550,191,&result));
    assert(result.expected_ticket==101 && result.record_slot==2 && !result.record_generation);
    assert(result.record_primaries==3 && result.record_matches==1);
    assert(result.seal_ticket==101 && result.seal_primaries==3 && result.seal_matches==1);
    assert(result.queue_ticket==101 && result.queue_slot==2 && result.queue_commands==4);
    assert(result.queue_matches==1 && !result.queue_result && result.queue_replay_until==UINT64_MAX);
    assert(result.fence_waits==1 && result.fence_matches==1 && result.published && !result.reused);
    /* Three split/continuation pairs cannot replace the source's receipt. */
    for(unsigned child=0;child<6;child++) {
        slot_t *next=&g_ring[(3+child)%RING];
        *next=(slot_t){.cb=90+child,.nprimary=1,.fence=90+child};
        VkCommandBufferSubmitInfo next_command={next->cb};
        seal_queue(next,102+child,&next_command,1); publish(next);
    }
    assert(vk_submit_trace_read(1,550,191,&result));
    assert(result.queue_ticket==101 && result.queue_matches==1 && result.fence_waits==1);
    assert(result.current_done==107 && result.current_queued==107 && result.current_reserved==107);
    pins[2]=0; submit_trace_reset(slot);
    assert(vk_submit_trace_read(1,550,191,&result));
    assert(result.reused && result.first_reuse_done==107 && result.first_reuse_reserved==107);
    assert(!result.first_reuse_until && result.current_generation==1 && result.queue_ticket==101);
    /* An omitted endpoint CB is observable despite successful queue/fence
       callbacks; receipts never turn it into submission authority. */
    VkCommandBuffer new_primaries[]={44,55,66};
    VkCommandBufferSubmitInfo missing[]={{44},{66}};
    *slot=(slot_t){.cb=66,.primary=new_primaries,.nprimary=3,.fence=88};
    vk_submit_trace_watch(1,551,191,55);
    seal_queue(slot,108,missing,2);
    slot->fence=89; submit_trace_wait(slot);
    assert(vk_submit_trace_read(1,551,191,&result));
    assert(result.record_generation==1 && result.record_matches==1 && result.seal_matches==1);
    assert(result.queue_commands==2 && !result.queue_matches);
    assert(result.fence_waits==1 && !result.fence_matches && !result.published);
    /* Simulated premature reset is recorded, not corrected or authorized. */
    pins[2]=UINT64_MAX; submit_trace_reset(slot);
    assert(vk_submit_trace_read(1,551,191,&result));
    assert(result.reused && result.first_reuse_done==107 && result.queue_ticket==108);
    assert(result.first_reuse_until==UINT64_MAX && result.current_generation==2);
    assert(g_done==107 && g_reserved_fence==108 && pins[2]==UINT64_MAX);
    submit_trace_wait(slot); /* A different incarnation cannot certify the old fence. */
    assert(vk_submit_trace_read(1,551,191,&result) && result.fence_waits==1);
    vk_submit_trace before=result;
    assert(!vk_submit_trace_read(1,550,191,&result));
    assert(!vk_submit_trace_read(1,551,192,&result));
    assert(!vk_submit_trace_read(4,551,191,&result));
    assert(!memcmp(&before,&result,sizeof result));
    vk_submit_trace_watch(4,700,192,55);
    assert(vk_submit_trace_read(1,551,191,&result) && result.frame==551);
    puts("production submit receipts: actual membership, fence identity and three-child reuse passed");
}
'''
        output = self.compile_run(stubs + functions + probe, ('-pthread', '-Wall', '-Wextra', '-Werror'))
        self.assertIn('production submit receipts:', output)

    def test_present_completion_receipt_is_single_call_and_passive(self):
        source = (GFX / 'vk_draw.c').read_text()
        start = source.index('static int pres_fg_complete(')
        function = source[start:source.index('/* Every recorded child', start)]
        stubs = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
enum { NPRES=9 };
typedef struct {
    uint64_t frame,source_fence,fence,adaptive_epoch;
    int generated;
} pres_buf;
static pres_buf g_pres[NPRES];
static int enabled,selected,suspend_on_complete,result,calls,logs,ready_reads;
static int vk_fg_enabled(void) { return enabled; }
static int fg_status_selected(void) { return selected; }
static int vk_fg_complete(unsigned slot) {
    assert(slot==3); calls++; if(suspend_on_complete) enabled=0; return result;
}
static uint64_t vk_present_ready_ns(uint64_t ticket) { ready_reads++;return ticket*100; }
static void test_log(const char *format,...) {
    char line[1024]; va_list args; va_start(args,format);
    vsnprintf(line,sizeof line,format,args); va_end(args); logs++;
    assert(strstr(line,"frame=560 output=3 source-ticket=3095 output-ticket=3097"));
    assert(strstr(line,"source-ready-ns=309500 output-ready-ns=309700 generated=1 adaptive-epoch=183"));
}
#define FG_STATUS_LOG(...) test_log(__VA_ARGS__)
'''
        probe = r'''
int main(void) {
    g_pres[3]=(pres_buf){.frame=560,.source_fence=3095,.fence=3097,
        .adaptive_epoch=183,.generated=1};
    for(int before=0;before<2;before++) for(int scoped=0;scoped<2;scoped++)
        for(int suspend=0;suspend<2;suspend++) for(int accepted=0;accepted<2;accepted++) {
            enabled=before;selected=scoped;suspend_on_complete=suspend;result=accepted;
            calls=logs=ready_reads=0;
            assert(pres_fg_complete(3)==accepted && calls==1);
            int expected=before && scoped && suspend;
            assert(logs==expected && ready_reads==2*expected);
        }
    puts("production presenter completion receipt: one call, unchanged result passed");
}
'''
        output = self.compile_run(stubs + function + probe)
        self.assertIn('production presenter completion receipt: one call, unchanged result passed', output)

    def test_native_completion_preflight_preserves_owned_jobs_and_legacy_modes(self):
        source = (GFX / 'vk_framegen.c').read_text()
        start = source.index('vk_fg_completion_probe vk_fg_completion_preflight(')
        function = source[start:source.index('int vk_fg_complete(', start)]
        stubs = r'''
#include <assert.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include "framegen_budget_external.h"
enum { FG_OUTPUTS=9 };
typedef struct { _Atomic int busy,ended; unsigned source,previous; } test_output;
static struct {
    test_output output[FG_OUTPUTS]; uint64_t output_budget_frame[FG_OUTPUTS];
    int budget_override; fg_budget_policy budget;
} F;
static struct { int budget_enabled; fg_budget_external budget;
    fg_budget_external_group adaptive_cost[FG_BUDGET_FRAMES]; } FQ;
static int fg_generation[FG_OUTPUTS],fg_stats_mu,locks,unlocks;
static int adaptive=1,output_hz=120,enabled=1,neural;
static int vk_fg_adaptive(void) { return adaptive; }
static unsigned runtime_fps_adaptive_output_hz(void) { return output_hz; }
static int vk_fg_enabled(void) { return enabled; }
static int vk_fg_neural_requested(void) { return neural; }
static int vk_fg_generation_state(const int *state) { return *state; }
static void pthread_mutex_lock(int *lock) { assert(!*lock); *lock=1; locks++; }
static void pthread_mutex_unlock(int *lock) { assert(*lock); *lock=0; unlocks++; }
'''
        probe = r'''
static void expect_native(unsigned state,unsigned reason,uint64_t ticket) {
    unsigned char before[sizeof F],external_before[sizeof FQ];
    memcpy(before,&F,sizeof F); memcpy(external_before,&FQ,sizeof FQ);
    int before_locks=locks,before_unlocks=unlocks;
    vk_fg_completion_probe r=vk_fg_completion_preflight(2);
    assert(r.state==state && r.reason==reason && r.ticket==ticket);
    assert(r.frame==F.output_budget_frame[2] && !r.external_pending);
    /* Observation must preserve both source ownership and the entire cost
       ledger, even on refusal; completion remains a separate operation. */
    assert(!memcmp(before,&F,sizeof F) && !memcmp(external_before,&FQ,sizeof FQ));
    assert(locks==before_locks+1 && unlocks==before_unlocks+1 && !fg_stats_mu);
}
static void native_case(unsigned children,unsigned failure) {
    memset(&F,0,sizeof F); memset(&FQ,0,sizeof FQ);
    F.output[2]=(test_output){.busy=1,.ended=1,.source=1,.previous=0};
    F.output_budget_frame[2]=3;
    /* The second selector also encounters an unusable external sidecar.
       Both neural engines must select the renderer's native ticket policy. */
    FQ.budget_enabled=neural==2;
    fg_budget_sample(&F.budget,1,8,1); fg_budget_seal(&F.budget,1,1);
    fg_budget_sample(&F.budget,2,8,1); fg_budget_seal(&F.budget,2,2);
    fg_budget_sample(&F.budget,3,8,1);
    fg_budget_synthetic(&F.budget,4,3+children);
    for(unsigned retry=0;retry<3;retry++)
        expect_native(VK_FG_COMPLETION_PENDING,VK_FG_COMPLETION_UNSEALED,0);
    fg_budget_seal(&F.budget,3,3+children);
    expect_native(VK_FG_COMPLETION_PENDING,VK_FG_COMPLETION_GPU_PENDING,3+children);
    for(unsigned child=1;child<=children;child++) {
        fg_budget_sample(&F.budget,3+child,
            failure==2 ? FG_BUDGET_TARGET_MS/children : 1,
            !(failure==1 && child==children));
        if(child<children)
            expect_native(VK_FG_COMPLETION_PENDING,VK_FG_COMPLETION_GPU_PENDING,3+children);
    }
    expect_native(failure ? VK_FG_COMPLETION_REFUSED : VK_FG_COMPLETION_READY,
        failure==1 ? VK_FG_COMPLETION_INVALID :
        failure==2 ? VK_FG_COMPLETION_OVERLOAD : VK_FG_COMPLETION_NONE,3+children);
    F.output_budget_frame[2]+=FG_BUDGET_FRAMES;
    expect_native(VK_FG_COMPLETION_REFUSED,VK_FG_COMPLETION_IDENTITY,0);
}
int main(void) {
    /* Inactive/legacy/prepared/override callers retain ordinary completion.
       No output state, mutex or actual-cost policy is consumed in these paths. */
    adaptive=0;
    assert(vk_fg_completion_preflight(100).state==VK_FG_COMPLETION_READY);
    adaptive=1; output_hz=0;
    assert(vk_fg_completion_preflight(100).state==VK_FG_COMPLETION_READY);
    output_hz=120;
    assert(vk_fg_completion_preflight(100).state==VK_FG_COMPLETION_REFUSED);
    assert(vk_fg_completion_preflight(2).reason==VK_FG_COMPLETION_OUTPUT_STATE);
    F.output[2]=(test_output){.busy=1,.ended=1,.source=1,.previous=0};
    fg_generation[2]=4;
    assert(vk_fg_completion_preflight(2).state==VK_FG_COMPLETION_READY);
    fg_generation[2]=0; F.budget_override=1;
    assert(vk_fg_completion_preflight(2).state==VK_FG_COMPLETION_READY);
    F.budget_override=0;
    assert(!locks && !unlocks);

    FQ.budget_enabled=1; F.output_budget_frame[2]=3;
    fg_budget_sample(&F.budget,1,8,1); fg_budget_seal(&F.budget,1,1);
    fg_budget_sample(&F.budget,2,8,1); fg_budget_seal(&F.budget,2,2);
    fg_budget_external_group *group=&FQ.adaptive_cost[3];
    for(unsigned child=0;child<3;child++) fg_budget_external_group_begin(&FQ.budget,group,3);
    fg_budget_external_sample(&F.budget,&FQ.budget,3,8,1);
    fg_budget_synthetic(&F.budget,4,6);
    fg_budget_external_sample(&F.budget,&FQ.budget,4,1,1);
    fg_budget_external_group_end(&F.budget,&FQ.budget,group,3,1,1);
    for(unsigned retry=0;retry<10;retry++) {
        vk_fg_completion_probe r=vk_fg_completion_preflight(2);
        assert(r.state==VK_FG_COMPLETION_PENDING && r.reason==VK_FG_COMPLETION_UNSEALED);
        assert(r.frame==3 && !r.ticket && r.external_pending==2);
        assert(F.output[2].busy==1 && F.output[2].ended==1 &&
            F.output[2].source==1 && F.output[2].previous==0 && !fg_generation[2]);
        assert(group->pending==2 && !group->sealed);
    }
    fg_budget_external_group_seal(&F.budget,&FQ.budget,group,3);
    fg_budget_external_seal(&F.budget,&FQ.budget,3,6);
    vk_fg_completion_probe r=vk_fg_completion_preflight(2);
    assert(r.state==VK_FG_COMPLETION_PENDING && r.ticket==6);
    fg_budget_external_sample(&F.budget,&FQ.budget,5,1,1);
    fg_budget_external_sample(&F.budget,&FQ.budget,6,1,1);
    fg_budget_external_group_end(&F.budget,&FQ.budget,group,3,1,1);
    fg_budget_external_group_end(&F.budget,&FQ.budget,group,3,1,1);
    r=vk_fg_completion_preflight(2);
    assert(r.state==VK_FG_COMPLETION_READY && r.ticket==6);
    assert(F.output[2].busy==1 && F.output[2].ended==1);
    assert(fg_budget_completed(&F.budget,3).status==FG_BUDGET_ACCEPT);

    F.output_budget_frame[2]=3+FG_BUDGET_FRAMES;
    assert(vk_fg_completion_preflight(2).reason==VK_FG_COMPLETION_IDENTITY);
    F.output_budget_frame[2]=3; enabled=0;
    assert(vk_fg_completion_preflight(2).state==VK_FG_COMPLETION_REFUSED);
    enabled=1; F.output[2].ended=0;
    assert(vk_fg_completion_preflight(2).reason==VK_FG_COMPLETION_OUTPUT_STATE);
    assert(F.output[2].busy==1 && locks==unlocks && !fg_stats_mu);
    /* Execute the production preflight and native helper for 2x/3x/4x,
       retaining pending siblings and refusing invalid or over-budget work. */
    for(neural=1;neural<=2;neural++)
        for(unsigned children=1;children<=3;children++)
            for(unsigned failure=0;failure<3;failure++) native_case(children,failure);
    puts("production native completion preflight: owned pending jobs and legacy modes passed");
}
'''
        output = self.compile_run(stubs + function + probe)
        self.assertIn('production native completion preflight:', output)

    def test_optional_qcom_harvest_never_waits_for_context_ownership(self):
        source = (GFX / 'vk_framegen_qcom.c').read_text()
        start = source.index('static int qcom_harvest_begin(')
        function = source[start:source.index('static void qcom_harvest(', start)]
        stubs = r'''
#include <assert.h>
#include <errno.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
static struct { pthread_mutex_t mu; _Atomic int live,pending_jobs; int initialized; }
    Q={.mu=PTHREAD_MUTEX_INITIALIZER};
static _Atomic int context_calls;
static int context_ok=1;
static int current(void) {
    /* Context work may begin only while the original ownership mutex is held. */
    assert(pthread_mutex_trylock(&Q.mu)==EBUSY);
    atomic_fetch_add(&context_calls,1); return context_ok;
}
'''
        probe = r'''
static pthread_mutex_t gate=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed=PTHREAD_COND_INITIALIZER;
static int started,ordinary_result;
static void *ordinary(void *unused) {
    (void)unused;
    pthread_mutex_lock(&gate); started=1; pthread_cond_signal(&changed); pthread_mutex_unlock(&gate);
    ordinary_result=qcom_harvest_begin(0);
    if(ordinary_result) pthread_mutex_unlock(&Q.mu);
    return NULL;
}
int main(void) {
    Q.live=1; Q.pending_jobs=3; Q.initialized=1;
    pthread_mutex_lock(&Q.mu);
    for(unsigned retry=0;retry<10;retry++) {
        assert(!qcom_harvest_begin(1));
        assert(!context_calls && Q.pending_jobs==3);
    }
    /* Ordinary completion still waits for the same context ownership instead
       of silently skipping its existing harvest. */
    pthread_t worker; assert(!pthread_create(&worker,NULL,ordinary,NULL));
    pthread_mutex_lock(&gate);
    while(!started) pthread_cond_wait(&changed,&gate);
    assert(!context_calls); pthread_mutex_unlock(&gate);
    pthread_mutex_unlock(&Q.mu);
    assert(!pthread_join(worker,NULL) && ordinary_result && context_calls==1);

    Q.live=0; assert(!qcom_harvest_begin(1) && context_calls==1);
    Q.live=1; Q.pending_jobs=0; assert(!qcom_harvest_begin(1) && context_calls==1);
    Q.pending_jobs=3; Q.initialized=0;
    assert(!qcom_harvest_begin(1) && context_calls==1);
    assert(!pthread_mutex_trylock(&Q.mu)); pthread_mutex_unlock(&Q.mu);
    Q.initialized=1; context_ok=0;
    assert(!qcom_harvest_begin(1) && context_calls==2);
    assert(!pthread_mutex_trylock(&Q.mu)); pthread_mutex_unlock(&Q.mu);
    context_ok=1;
    assert(qcom_harvest_begin(1) && context_calls==3 && Q.pending_jobs==3);
    assert(pthread_mutex_trylock(&Q.mu)==EBUSY);
    pthread_mutex_unlock(&Q.mu);
    puts("production QCOM optional harvest: busy context skipped, ordinary ownership preserved");
}
'''
        output = self.compile_run(stubs + function + probe, ('-pthread',))
        self.assertIn('production QCOM optional harvest:', output)


if __name__ == '__main__':
    unittest.main()
