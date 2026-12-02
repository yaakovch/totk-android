/* CPU-only production policy tests. No Android, AFME execution or physical
 * scanout claim. make framegenoutputtest TARGET=linux CC=cc OUT=<scratch> */
#include "framegen_output.h"
#include "framegen_adaptive_plan.h"
#include "framegen_adaptive_pace.h"
#include <assert.h>
#include <stdio.h>

static const uint64_t second=UINT64_C(1000000000),r60=16666667,r120=8333333;
static void configuration(void) {
    assert(fg_output_parse_target(NULL)==0 && fg_output_parse_real_cap(NULL)==60);
    for (unsigned hz=30;hz<=120;hz++) {
        char value[8]; snprintf(value,sizeof value,"%u",hz);
        assert(fg_output_parse_target(value)==(int)hz);
    }
    const char *bad[]={"","0","29","121","-60","+60","060","60 "," 60","60fps",
        "60.0","4294967356","999999999999999999999999999999999999"};
    for (unsigned i=0;i<sizeof bad/sizeof *bad;i++) assert(fg_output_parse_target(bad[i])<0);
    assert(fg_output_parse_real_cap("30")==30 && fg_output_parse_real_cap("60")==60);
    assert(fg_output_parse_real_cap("45")<0 && fg_output_parse_real_cap("120")<0);
    assert(fg_output_effective_hz(120,r60)==60 && fg_output_effective_hz(90,r120)==90);
    assert(!fg_output_effective_hz(90,11111111) && !fg_output_period(90,11111111));
    assert(!fg_output_period(121,r120) && !fg_output_period(29,r60));
    assert(fg_output_real_cap(60,30)==30 && fg_output_real_cap(60,45)==45);
    assert(fg_output_real_cap(60,120)==60 && fg_output_real_cap(30,120)==30);
    for (unsigned factor=2;factor<=4;factor++)
        assert(fg_output_max_children(30,30*factor)==factor-1);
    assert(fg_output_max_children(60,30)==4 && fg_output_max_children(60,120)==4);
}
static void fractional_targets(void) {
    for (unsigned physical=60;physical<=120;physical+=60) {
        uint64_t refresh=physical==60 ? r60 : r120;
        for (unsigned target=30;target<=120;target++) {
            unsigned effective=target<physical ? target : physical;
            uint64_t period=fg_output_period(target,refresh);
            for (unsigned source=25;source<=60;source+=5) {
                if (source>effective) continue;
                fg_adaptive_plan p={0};
                uint64_t generated=0,start=second,now=start;
                unsigned frames=source*20;
                assert(!fg_adaptive_plan_outputs_target(&p,now,refresh,FG_ADAPTIVE_ACTIVE,target));
                for (unsigned i=1;i<=frames;i++) {
                    now=start+(uint64_t)i*second/source;
                    unsigned count=fg_adaptive_plan_outputs_target(&p,now,refresh,FG_ADAPTIVE_ACTIVE,target);
                    generated+=count;
                    assert(count<=4 && p.credit_ns<period);
                    /* Long-run total output never exceeds the requested or physical
                     * rate; one nanosecond integer rounding at an exact real endpoint
                     * is allowed for the already-existing real, never generation. */
                    assert(generated+i<=(now-start+period-1)/period);
                }
                uint64_t desired=(now-start)/period;
                if (desired>frames) assert(generated+frames+50>=desired);
                else assert(!generated);
            }
        }
    }
}
static void target_changes_and_misses(void) {
    fg_adaptive_plan p={0};
    uint64_t now=second;
    fg_adaptive_plan_outputs_target(&p,now,r120,FG_ADAPTIVE_ACTIVE,90);
    for (unsigned i=0;i<100;i++) {
        now+=33333334;
        (void)fg_adaptive_plan_outputs_target(&p,now,r120,FG_ADAPTIVE_ACTIVE,90);
    }
    assert(p.samples && p.ceiling);
    assert(!fg_adaptive_plan_outputs_target(&p,now+33333334,r120,FG_ADAPTIVE_ACTIVE,73));
    assert(!p.samples && !p.credit_ns && !p.ceiling);
    assert(!fg_adaptive_plan_outputs_target(&p,now+1000000000,r120,FG_ADAPTIVE_ACTIVE,73));
    assert(!p.last_present_ns && !p.credit_ns);
    assert(!fg_adaptive_plan_outputs_target(&p,now+1033333334,r120,FG_ADAPTIVE_ACTIVE,73));
    assert(!p.samples);
    assert(!fg_adaptive_plan_outputs_target(&p,now+1066666668,11111111,FG_ADAPTIVE_ACTIVE,73));
    assert(!p.last_present_ns && !p.credit_ns);
    assert(!fg_adaptive_plan_outputs_target(&p,now+1100000002,r120,FG_ADAPTIVE_SCENE,73));
    assert(!p.last_present_ns && !p.credit_ns);
}
static void physical_slots(void) {
    uint64_t base=second,dt=33333334;
    assert(fg_output_child_target(base,r120,dt,1,0,base)==base+2*r120);
    assert(fg_output_child_target(base,r120,dt,2,0,base)==base+r120);
    assert(fg_output_child_target(base,r120,dt,2,1,base)==base+3*r120);
    for (unsigned n=0;n<3;n++)
        assert(fg_output_child_target(base,r120,dt,3,n,base)==base+(n+1)*r120);
    assert(fg_output_child_target(base,r60,dt,1,0,base)==base+r60);
    assert(!fg_output_child_target(base,r60,dt,2,0,base));
    assert(!fg_output_child_target(base,r120,dt,1,0,base+2*r120));
    assert(!fg_output_child_target(UINT64_MAX-r120,r120,dt,1,0,base));
    assert(!fg_output_child_target(base,11111111,dt,1,0,base));
    assert(!fg_output_child_target(base,r120,40000001,1,0,base));
    for (uint64_t interval=16666667;interval<=40000000;interval+=7919) {
        for (unsigned children=1;children<=4;children++) {
            if (children>(interval-1)/r120) continue;
            uint64_t previous=base;
            for (unsigned n=0;n<children;n++) {
                uint64_t target=fg_output_child_target(base,r120,interval,children,n,base);
                assert(target>previous && target<base+interval && (target-base)%r120==0);
                previous=target;
            }
        }
    }
}
static void real_cap(void) {
    for (unsigned cap=30;cap<=60;cap++) {
        uint64_t minimum=(second+cap-1)/cap,last=second;
        assert(fg_adaptive_pace_deadline_cap(last,last+1,r120,cap)==last+minimum);
        assert(fg_adaptive_pace_deadline_cap(last,last+second,r120,cap)==last+second);
        assert(fg_adaptive_pace_deadline_cap(UINT64_MAX-1,UINT64_MAX-1,r120,cap)==UINT64_MAX);
        for (unsigned i=0;i<100;i++) {
            uint64_t ready=last+1000000+(i%11==0 ? second : 0);
            uint64_t next=fg_adaptive_pace_deadline_cap(last,ready,r120,cap);
            assert(next>=ready && next-last>=minimum);
            last=next+(i%7)*1000; /* Actual post-sleep wake, never planned phase. */
        }
    }
}
int main(void) {
    configuration(); fractional_targets(); target_changes_and_misses(); physical_slots(); real_cap();
    puts("framegen output: integer targets30..120, fixed factor bounds, fractional counts, physical60/120 slots, reset/overflow refusal and strict real30..60 pacing passed (CPU policy only)");
    return 0;
}
