/* MIT. API33 timing for explicit multi-output profiles. These are copied
 * Android predictions, never fabricated display times or permission to skip
 * native completion/ownership checks. No clocks, waits or Android calls. */
#pragma once
#include <stdint.h>
#include <string.h>
#include "framegen_output.h"
#include "../../runtime/present_clock.h"

enum { FG_OUTPUT_TIMELINE_CHILDREN = 4 };
#define FG_OUTPUT_TIMELINE_GUARD_NS UINT64_C(1000000)
typedef struct {
    runtime_present_timeline_entry real;
    unsigned index;
    uint64_t generation, refresh_ns;
} fg_output_timeline_reservation;

static inline int fg_output_timeline_selected(const char *mode, const char *engine,
        const char *slots, const char *target) {
    return mode && !strcmp(mode,"adaptive") && engine &&
        (!strcmp(engine,"qcom") || !strcmp(engine,"lsfg") || !strcmp(engine,"mako")) &&
        runtime_present_adaptive_slots_request(slots)==0 && fg_output_parse_target(target)>0;
}
/* Fixed 3x/4x profiles need time for every sibling's measured GPU interval.
 * Only an absent override selects this extra lead. Preserve the historical
 * exact-2/otherwise-1 rule for EVERY explicit value, including empty/invalid.
 * The getter latches this once; reservation still selects actual future API
 * entries and never changes an existing job's deadline or simulation anchor. */
static inline unsigned fg_output_lead_refreshes(const char *value, const char *mode,
        const char *engine, const char *slots, const char *target, const char *real_cap) {
    if (value) return !strcmp(value,"2") ? 2u : 1u;
    return fg_output_timeline_selected(mode,engine,slots,target) &&
        real_cap && !strcmp(real_cap,"30") &&
        (!strcmp(target,"90") || !strcmp(target,"120")) ? 2u : 1u;
}
/* Explicit 0 remains a diagnostic opt-out; absent enables only the selected
 * Lab profiles. Invalid values never silently request a different policy. */
static inline int fg_output_timeline_request(const char *value) {
    return !value || !strcmp(value,"1") ? 1 : !strcmp(value,"0") ? 0 : -1;
}
/* Reserve a NEW real after both the last real reservation and committed
 * publication. The caller holds its queue lock until enqueue. Use the actual
 * deadline for GPU headroom; expected-present may be another refresh later.
 * Failure leaves out untouched. Existing queued targets are never shifted. */
static inline int fg_output_timeline_reserve(const runtime_present_timelines *clock,
        uint64_t now, unsigned lead, uint64_t floor,
        fg_output_timeline_reservation *out) {
    if (!out || lead<1 || lead>2 || !runtime_present_adaptive_slot_timelines_fresh(clock,now,0) ||
            !fg_output_clock_hz(clock->refresh_ns)) return 0;
    uint64_t headroom=lead*clock->refresh_ns+FG_OUTPUT_TIMELINE_GUARD_NS;
    if (now>(uint64_t)INT64_MAX-headroom) return 0;
    uint64_t minimum=now+headroom, distinct=(clock->refresh_ns+1)/2;
    for (unsigned i=clock->preferred;i<clock->count;i++) {
        const runtime_present_timeline_entry *entry=&clock->entries[i];
        if (entry->deadline_ns<minimum || entry->expected_ns<=floor ||
                (floor && entry->expected_ns-floor<distinct)) continue;
        *out=(fg_output_timeline_reservation){*entry,i,clock->generation,clock->refresh_ns};
        return 1;
    }
    return 0;
}
/* Choose distinct actual entries nearest equally spaced phases within the
 * immutable measured source interval. A calibrated period is not authority
 * to invent the API's phase or ID. Insufficient entries for this count forfeit
 * the plan; late attempts are refused separately, never moved to later IDs. */
static inline unsigned fg_output_timeline_children(const runtime_present_timelines *clock,
        const fg_output_timeline_reservation *real, uint64_t interval, unsigned count,
        runtime_present_timeline_entry children[FG_OUTPUT_TIMELINE_CHILDREN]) {
    if (!clock || !real || !children || !interval || interval>UINT64_C(40000000) ||
            !count || count>FG_OUTPUT_TIMELINE_CHILDREN || clock->generation!=real->generation ||
            clock->refresh_ns!=real->refresh_ns || real->index>=clock->count ||
            memcmp(&clock->entries[real->index],&real->real,sizeof(real->real))) return 0;
    unsigned first=real->index+1,end=first;
    while (end<clock->count && clock->entries[end].expected_ns>real->real.expected_ns &&
            clock->entries[end].expected_ns-real->real.expected_ns<interval) end++;
    if (end-first<count) return 0;
    for (unsigned n=0;n<count;n++) {
        unsigned last=end-(count-n),selected=first;
        uint64_t ideal=(uint64_t)(n+1)*interval, best=UINT64_MAX;
        for (unsigned i=first;i<=last;i++) {
            uint64_t actual=(clock->entries[i].expected_ns-real->real.expected_ns)*(count+1);
            uint64_t error=actual>ideal ? actual-ideal : ideal-actual;
            if (error<best) { best=error; selected=i; }
        }
        children[n]=clock->entries[selected]; first=selected+1;
    }
    return count;
}
/* An old callback's still-future ID remains that exact prediction. A newer
 * callback need not repeat its ID. Require a fresh current clock in the same
 * epoch/display and the original deadline; never substitute a newer ID. */
static inline int fg_output_timeline_current(const runtime_present_timelines *clock,
        uint64_t generation, uint64_t refresh, int source_display, int window_display,
        runtime_present_timeline_entry entry, uint64_t now) {
    return runtime_present_adaptive_slot_timelines_fresh(clock,now,0) &&
        runtime_present_adaptive_slot_clock_matches(clock,generation,refresh,source_display,window_display) &&
        entry.vsync_id>=0 && entry.expected_ns && entry.expected_ns<=(uint64_t)INT64_MAX &&
        entry.deadline_ns && entry.deadline_ns<=entry.expected_ns && now<entry.deadline_ns;
}
static inline uint64_t fg_output_timeline_release(runtime_present_timeline_entry entry) {
    return entry.vsync_id>=0 && entry.deadline_ns>FG_OUTPUT_TIMELINE_GUARD_NS ?
        entry.deadline_ns-FG_OUTPUT_TIMELINE_GUARD_NS : 0;
}
static inline int fg_output_timeline_ready(uint64_t source_ready, uint64_t output_ready,
        uint64_t source_deadline, uint64_t child_deadline) {
    return source_ready && output_ready && source_deadline && child_deadline &&
        source_ready<source_deadline && output_ready<child_deadline;
}
