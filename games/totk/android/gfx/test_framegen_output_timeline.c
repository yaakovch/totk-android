/* Production API-entry policy only; no Android, GPU, or scanout simulation. */
#include "framegen_output_timeline.h"
#include "framegen_adaptive.h"
#include "vk_present_slots.h"
#include <stdio.h>
#include <stdlib.h>

static unsigned checks;
#define CHECK(x) do { checks++; if (!(x)) { fprintf(stderr,"line %d: %s\n",__LINE__,#x); exit(1); } } while (0)
#define BASE UINT64_C(1000000000)
#define PERIOD UINT64_C(8333333)
static runtime_present_timelines snapshot(void) {
    runtime_present_timelines c={.frame_ns=BASE,.sampled_ns=BASE+500000,
        .generation=9,.refresh_ns=PERIOD,.count=10};
    for (unsigned i=0;i<c.count;i++) {
        uint64_t expected=BASE+20000000+i*PERIOD+(i?i*1500:0);
        c.entries[i]=(runtime_present_timeline_entry){expected,expected-9500000,
            i ? (int64_t)(1000-i*7) : 0};
    }
    return c;
}
static void profile_lead(void) {
    const struct { const char *mode; unsigned lead; } modes[]={
        {NULL,1},{"",1},{"0",1},{"1",1},{"interp",1},{"hybrid",1},
        {"locked",1},{"adaptive",2},{"ADAPTIVE",1}
    };
    const struct { const char *value; unsigned lead; } overrides[]={
        {"",1},{"0",1},{"1",1},{"2",2},{"3",1},{"02",1},
        {" 2",1},{"2 ",1},{"-2",1},{"true",1}
    };
    for (unsigned m=0;m<sizeof modes/sizeof *modes;m++) {
        CHECK(fg_output_lead_refreshes(NULL,modes[m].mode,"qcom","0","120","30")==modes[m].lead);
        for (unsigned o=0;o<sizeof overrides/sizeof *overrides;o++)
            CHECK(fg_output_lead_refreshes(overrides[o].value,modes[m].mode,
                "qcom","0","120","30")==overrides[o].lead);
    }
    /* Adaptive keeps one refresh even when its target equals fixed3x/4x.
     * Nearby/custom targets with a30 cap do not acquire this new default. */
    for (unsigned target=30;target<=120;target++) {
        char text[4]; snprintf(text,sizeof text,"%u",target);
        CHECK(fg_output_lead_refreshes(NULL,"adaptive","qcom","0",text,"60")==1);
        CHECK(fg_output_lead_refreshes(NULL,"adaptive","qcom","0",text,"30")==
            (target==90 || target==120 ? 2u:1u));
    }
    const char *other_engines[]={NULL,"","QCOM","camera","LSFG","MAKO"};
    for (unsigned i=0;i<sizeof other_engines/sizeof *other_engines;i++)
        CHECK(fg_output_lead_refreshes(NULL,"adaptive",other_engines[i],"0","120","30")==1);
    const char *other_slots[]={"1","","00","2","bad"};
    for (unsigned i=0;i<sizeof other_slots/sizeof *other_slots;i++)
        CHECK(fg_output_lead_refreshes(NULL,"adaptive","qcom",other_slots[i],"120","30")==1);
    CHECK(fg_output_lead_refreshes(NULL,"adaptive","qcom",NULL,"90","30")==2);
    const char *other_caps[]={NULL,"","030","45","60","120"};
    for (unsigned i=0;i<sizeof other_caps/sizeof *other_caps;i++)
        CHECK(fg_output_lead_refreshes(NULL,"adaptive","qcom","0","120",other_caps[i])==1);
    const char *other_targets[]={NULL,"","29","090","0120","121","120 ","bad"};
    for (unsigned i=0;i<sizeof other_targets/sizeof *other_targets;i++)
        CHECK(fg_output_lead_refreshes(NULL,"adaptive","qcom","0",other_targets[i],"30")==1);
    CHECK(fg_output_lead_refreshes("2",NULL,NULL,NULL,NULL,NULL)==2);
}
static void profile_reservations(void) {
    const struct { const char *target,*cap; unsigned children,source_ticks,index,buffers; } profiles[]={
        {"60","30",1,4,0,7},  /* Fixed2x. */
        {"90","30",2,4,1,8},  /* Fixed3x: one later API entry. */
        {"120","30",3,4,1,8}, /* Fixed4x: one later API entry. */
        {"120","60",1,2,0,7}, /* Adaptive120 keeps its successful lead. */
        {"73","60",1,2,0,7}
    };
    runtime_present_timelines c=snapshot();
    const uint64_t now=BASE+1000000;
    for (unsigned p=0;p<sizeof profiles/sizeof *profiles;p++) {
        unsigned lead=fg_output_lead_refreshes(NULL,"adaptive","qcom","0",
            profiles[p].target,profiles[p].cap);
        fg_output_timeline_reservation previous={0},next={0};
        CHECK(fg_output_timeline_reserve(&c,now,1,0,&previous));
        fg_output_timeline_reservation saved=previous;
        CHECK(fg_output_timeline_reserve(&c,now,lead,0,&next));
        CHECK(next.index==profiles[p].index);
        CHECK(!memcmp(&next.real,&c.entries[next.index],sizeof next.real));
        CHECK(next.real.deadline_ns>=now+lead*PERIOD+FG_OUTPUT_TIMELINE_GUARD_NS);
        const uint64_t interval=profiles[p].source_ticks*PERIOD;
        runtime_present_timeline_entry old_children[4],children[4];
        CHECK(fg_output_timeline_children(&c,&previous,interval,profiles[p].children,old_children)==profiles[p].children);
        CHECK(fg_output_timeline_children(&c,&next,interval,profiles[p].children,children)==profiles[p].children);
        for (unsigned n=0;n<profiles[p].children;n++) {
            fg_adaptive_policy phase={.previous={.sim_ns=100,.anchor_ns=BASE-interval},
                .current={.sim_ns=200,.anchor_ns=BASE},.display_anchor_ns=previous.real.expected_ns,
                .state=FG_ADAPTIVE_ACTIVE};
            float old_phase=-1,new_phase=-1;
            CHECK(fg_adaptive_phase(&phase,old_children[n].expected_ns,0,&old_phase));
            phase.display_anchor_ns=next.real.expected_ns;
            CHECK(fg_adaptive_phase(&phase,children[n].expected_ns,0,&new_phase));
            CHECK(fabsf(new_phase-old_phase)<0.000001f);
            CHECK(phase.previous.anchor_ns==BASE-interval && phase.current.anchor_ns==BASE);
            if (profiles[p].children==3)
                CHECK(children[n].vsync_id==c.entries[next.index+n+1].vsync_id);
        }
        CHECK(!memcmp(&previous,&saved,sizeof saved)); /* New lead never retimes queued work. */
        for (unsigned requested=0;requested<=4;requested++) {
            CHECK(vk_present_slots_buffers(1,lead,requested,0)==profiles[p].buffers);
            CHECK(vk_present_slots_buffers(1,lead,requested,1)==profiles[p].buffers+1);
            CHECK(vk_present_slots_buffers(1,lead,requested,1)<=VK_PRESENT_SLOT_CAPACITY);
        }
    }
    /* Extra lead cannot invent missing future predictions or compress phases. */
    fg_output_timeline_reservation real={0},saved={.index=99};
    c.count=1; real=saved;
    CHECK(!fg_output_timeline_reserve(&c,now,2,0,&real));
    CHECK(!memcmp(&real,&saved,sizeof real));
    c.count=4;
    CHECK(fg_output_timeline_reserve(&c,now,2,0,&real));
    runtime_present_timeline_entry children[4]={{.vsync_id=-99}};
    CHECK(!fg_output_timeline_children(&c,&real,4*PERIOD,3,children));
    CHECK(children[0].vsync_id==-99);
}
int main(void) {
    profile_lead(); profile_reservations();
    CHECK(fg_output_timeline_selected("adaptive","qcom","0","120"));
    CHECK(fg_output_timeline_selected("adaptive","qcom",NULL,"73"));
    CHECK(!fg_output_timeline_selected("adaptive","qcom","1","120"));
    CHECK(!fg_output_timeline_selected("adaptive","qcom","bad","120"));
    CHECK(!fg_output_timeline_selected("locked","qcom","0","120"));
    CHECK(fg_output_timeline_selected("adaptive","lsfg","0","120"));
    CHECK(fg_output_timeline_selected("adaptive","mako","0","120"));
    CHECK(fg_output_lead_refreshes(NULL,"adaptive","lsfg","0","120","30")==2);
    CHECK(fg_output_lead_refreshes(NULL,"adaptive","mako","0","90","30")==2);
    CHECK(!fg_output_timeline_selected("adaptive","mako","1","120"));
    CHECK(!fg_output_timeline_selected("adaptive","qcom","0",NULL));
    CHECK(!fg_output_timeline_selected("adaptive","qcom","0","0120"));
    CHECK(fg_output_timeline_request(NULL)==1 && fg_output_timeline_request("1")==1);
    CHECK(fg_output_timeline_request("0")==0 && fg_output_timeline_request("true")==-1);
    runtime_present_timelines c=snapshot();
    const uint64_t now=BASE+1000000;
    fg_output_timeline_reservation real={0},saved;
    CHECK(fg_output_timeline_reserve(&c,now,1,0,&real));
    CHECK(real.index==0 && real.real.vsync_id==0 && real.generation==c.generation);
    CHECK(!memcmp(&real.real,&c.entries[0],sizeof real.real));
    saved=real;
    CHECK(fg_output_timeline_reserve(&c,now,2,0,&real));
    CHECK(real.index==1); /* Real deadline, not expected time, provides GPU lead. */
    CHECK(fg_output_timeline_reserve(&c,now,1,c.entries[2].expected_ns,&real));
    CHECK(real.index==3); /* A committed child is a publication floor. */
    CHECK(fg_output_timeline_reserve(&c,now,1,c.entries[2].expected_ns+1000,&real));
    CHECK(real.index==3); /* Recalibration drift cannot reclaim the same refresh. */
    CHECK(fg_output_timeline_reserve(&c,now,1,c.entries[3].expected_ns-1000,&real));
    CHECK(real.index==4);
    for (unsigned kind=0;kind<11;kind++) {
        runtime_present_timelines bad=c;
        switch (kind) {
        case 0: bad.count=0; break;
        case 1: bad.preferred=bad.count; break;
        case 2: bad.frame_ns=now-2*PERIOD-1; break;
        case 3: bad.sampled_ns=now+1; break;
        case 4: bad.entries[2].vsync_id=-1; break;
        case 5: bad.entries[2].vsync_id=bad.entries[1].vsync_id; break;
        case 6: bad.entries[2].deadline_ns=bad.entries[2].expected_ns+1; break;
        case 7: bad.entries[2].expected_ns=bad.entries[1].expected_ns; break;
        case 8: bad.generation=0; break;
        case 9: bad.refresh_ns=UINT64_C(11111111); break;
        case 10: bad.count=RUNTIME_PRESENT_TIMELINE_CAPACITY+1; break;
        }
        real=saved;
        CHECK(!fg_output_timeline_reserve(&bad,now,1,0,&real));
        CHECK(!memcmp(&real,&saved,sizeof real)); /* Refusal never changes a reservation. */
    }
    real=saved;
    CHECK(!fg_output_timeline_reserve(&c,now,0,0,&real));
    CHECK(!fg_output_timeline_reserve(&c,now,3,0,&real));
    CHECK(!fg_output_timeline_reserve(&c,now,1,UINT64_MAX,&real));
    const uint64_t interval=4*PERIOD;
    for (unsigned count=1;count<=3;count++) {
        runtime_present_timeline_entry children[4];
        CHECK(fg_output_timeline_children(&c,&real,interval,count,children)==count);
        unsigned indices[3][3]={{2,0,0},{1,3,0},{1,2,3}};
        fg_adaptive_policy phase={.previous={.sim_ns=100,.anchor_ns=BASE-interval},
            .current={.sim_ns=200,.anchor_ns=BASE},.display_anchor_ns=real.real.expected_ns,
            .state=FG_ADAPTIVE_ACTIVE};
        for (unsigned n=0;n<count;n++) {
            CHECK(!memcmp(&children[n],&c.entries[indices[count-1][n]],sizeof children[n]));
            float value=-1;
            CHECK(fg_adaptive_phase(&phase,children[n].expected_ns,0,&value));
            float exact=(float)(children[n].expected_ns-real.real.expected_ns)/(float)interval;
            CHECK(fabsf(value-exact)<0.000001f);
            CHECK(phase.current.anchor_ns==BASE); /* Display lead never rewrites simulation. */
        }
    }
    runtime_present_timeline_entry children[4]={{.vsync_id=-99}};
    CHECK(!fg_output_timeline_children(&c,&real,interval,4,children));
    CHECK(children[0].vsync_id==-99);
    /* Arbitrary-rate count grants select real entries; the helper never earns
     * extra grants and never rounds a nominal period into a fabricated ID. */
    for (uint64_t dt=2*PERIOD;dt<=UINT64_C(40000000);dt+=111111) {
        for (unsigned count=1;count<=4;count++) {
            unsigned got=fg_output_timeline_children(&c,&real,dt,count,children);
            CHECK(!got || got==count);
            for (unsigned n=0;n<got;n++) {
                CHECK(children[n].expected_ns>real.real.expected_ns);
                CHECK(children[n].expected_ns-real.real.expected_ns<dt);
                CHECK(!n || children[n].expected_ns>children[n-1].expected_ns);
                int found=0;
                for (unsigned j=1;j<c.count;j++)
                    if (!memcmp(&children[n],&c.entries[j],sizeof children[n])) found=1;
                CHECK(found);
            }
        }
    }
    CHECK(fg_output_timeline_current(&c,c.generation,c.refresh_ns,0,0,real.real,now));
    CHECK(!fg_output_timeline_current(&c,c.generation+1,c.refresh_ns,0,0,real.real,now));
    CHECK(!fg_output_timeline_current(&c,c.generation,c.refresh_ns,0,1,real.real,now));
    CHECK(!fg_output_timeline_current(&c,c.generation,c.refresh_ns,-1,0,real.real,now));
    CHECK(!fg_output_timeline_current(&c,c.generation,c.refresh_ns,0,0,real.real,real.real.deadline_ns));
    runtime_present_timelines newer=c;
    for (unsigned i=0;i<newer.count;i++) newer.entries[i].vsync_id+=3000;
    CHECK(fg_output_timeline_current(&newer,c.generation,c.refresh_ns,0,0,real.real,now));
    CHECK(real.real.vsync_id==0); /* Later callback does not rewrite the reserved ID. */
    CHECK(fg_output_timeline_release(real.real)==real.real.deadline_ns-1000000);
    CHECK(fg_output_timeline_ready(10,20,11,21));
    CHECK(!fg_output_timeline_ready(0,20,11,21));
    CHECK(!fg_output_timeline_ready(11,20,11,21));
    CHECK(!fg_output_timeline_ready(10,21,11,21));
    printf("output API timeline: %u checks passed (CPU policy only)\n",checks);
    return 0;
}
