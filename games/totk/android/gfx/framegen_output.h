/* MIT. Experimental QCOM multi-output policy. These helpers choose counts and
 * physical display slots, never claim that a GPU job or scanout succeeded.
 * Only the existing qualified 60/120-Hz clocks are accepted. */
#pragma once
#include <stdint.h>

static inline int fg_output_parse_target(const char *value) {
    if (!value) return 0; /* Existing adaptive policy: follow physical refresh. */
    if (*value<'1' || *value>'9') return -1;
    unsigned hz=0;
    for (const char *p=value;*p;p++) {
        if (*p<'0' || *p>'9' || hz>120) return -1;
        hz=hz*10+(unsigned)(*p-'0');
    }
    return hz>=30 && hz<=120 ? (int)hz : -1;
}
static inline int fg_output_parse_real_cap(const char *value) {
    if (!value) return 60;
    int hz=fg_output_parse_target(value);
    return hz==30 || hz==60 ? hz : -1;
}
static inline unsigned fg_output_clock_hz(uint64_t refresh) {
    return refresh>=UINT64_C(16000000) && refresh<=UINT64_C(17300000) ? 60u :
        refresh>=UINT64_C(8000000) && refresh<=UINT64_C(8650000) ? 120u : 0u;
}
static inline unsigned fg_output_effective_hz(unsigned requested,uint64_t refresh) {
    unsigned physical=fg_output_clock_hz(refresh);
    if (!physical || (requested && (requested<30 || requested>120))) return 0;
    return !requested || requested>physical ? physical : requested;
}
/* Ceil the rational period, so a fractional-nanosecond target cannot earn more
 * output than requested. This is a count budget; physical phase is unchanged. */
static inline uint64_t fg_output_period(unsigned requested,uint64_t refresh) {
    unsigned hz=fg_output_effective_hz(requested,refresh);
    if (!hz) return 0;
    if (!requested) return refresh;
    uint64_t period=(UINT64_C(1000000000)+hz-1)/hz;
    return period>refresh ? period : refresh;
}
static inline unsigned fg_output_real_cap(unsigned selected_cap,unsigned requested) {
    unsigned cap=selected_cap==30 ? 30u : 60u;
    if (requested>=30 && requested<cap) cap=requested;
    return cap;
}
/* The three fixed UI profiles request a30 cap and60/90/120 output. Their
 * factors remain strict ceilings when game throughput falls below30. Adaptive
 * profiles request60 even when a low output target reduces the effective cap. */
static inline unsigned fg_output_max_children(unsigned selected_cap,unsigned requested) {
    return selected_cap==30 && requested>=60 && requested<=120 && requested%30==0 ?
        requested/30-1 : 4;
}
/* Distribute this real's permitted children over its measured source interval.
 * For a stable30 source on120Hz: x2 uses slot2; x3 slots1,3; x4 slots1,2,3.
 * Arbitrary targets use fractional count credit and mixed physical intervals.
 * Missed children are dropped, never shifted later or saved for a burst. */
static inline uint64_t fg_output_child_target(uint64_t real_slot,uint64_t refresh,
        uint64_t source_interval,unsigned children,unsigned child,uint64_t now) {
    if (!real_slot || !fg_output_clock_hz(refresh) || !source_interval ||
            source_interval>UINT64_C(40000000) || !children || children>4 || child>=children)
        return 0;
    uint64_t horizon=(source_interval-1)/refresh;
    if (children>horizon) return 0;
    uint64_t denominator=(uint64_t)(children+1)*refresh;
    uint64_t ordinal=((uint64_t)(child+1)*source_interval+denominator/2)/denominator;
    /* Near a whole-refresh boundary, rounding two ideal positions can choose
     * the same slot. Reserve one distinct ordinal for every remaining child. */
    uint64_t first=(uint64_t)child+1,last=horizon-(children-1-child);
    if (ordinal<first) ordinal=first;
    if (ordinal>last) ordinal=last;
    if (!ordinal || ordinal>horizon || ordinal>(UINT64_MAX-real_slot)/refresh) return 0;
    uint64_t target=real_slot+ordinal*refresh;
    return target>now ? target : 0;
}
