/* MIT. Original, allocation-free adaptive output-count budget.
 * Guest-present intervals determine demand/credit, never generated image phase.
 * Simulation timestamps and fixed-slot phase remain owned by framegen_adaptive.h.
 */
#pragma once
#include "framegen_adaptive.h"
#include "framegen_output.h"

enum {
    FG_ADAPTIVE_PLAN_MIN_SAMPLES=12,
    FG_ADAPTIVE_PLAN_CAPACITY=4,
    FG_ADAPTIVE_PLAN_DOWN_READS=3
};
#define FG_ADAPTIVE_PLAN_UP_NS UINT64_C(500000000)
typedef struct {
    uint64_t last_present_ns,refresh_ns,up_since_ns;
    /* Credit is output time in integer nanoseconds. Keeping only its
     * fractional output-period remainder prevents missed/warmup work becoming a
     * later burst, and avoids floating accumulation ever exceeding budget. */
    uint64_t credit_ns;
    /* Explicit neural Adaptive targets preserve exact negative credit across
     * intervals shorter than the target period. Credit/debt are mutually
     * exclusive; UINT64_MAX debt is an overflow latch that refuses work until
     * an ordinary epoch/clock/gap reset. Legacy callers never accumulate debt. */
    uint64_t debt_ns;
    /* Zero preserves the original follow-display policy/state representation. */
    uint64_t output_period_ns;
    double interval_ns; /* EMA is demand evidence only, not budget authority. */
    unsigned samples,ceiling,up_floor,down_reads,retain_short_intervals;
} fg_adaptive_plan;

static inline void fg_adaptive_plan_reset(fg_adaptive_plan *p) {
    *p=(fg_adaptive_plan){0};
}
/* Exact signed balance represented without signed overflow. Every real spends
 * one output period, including a short real interval. Never forgive negative
 * debt: doing so would manufacture work on alternating fast/slow intervals.
 * Spend every positive whole grant before caller clamps, so missed/warmup work
 * cannot be saved for a later burst. */
static inline unsigned fg_adaptive_plan_charge_neural(fg_adaptive_plan *p,
        uint64_t interval,uint64_t period) {
    if (p->debt_ns==UINT64_MAX) return 0;
    if (interval<=period) {
        uint64_t deficit=period-interval;
        if (deficit<=p->credit_ns) p->credit_ns-=deficit;
        else {
            deficit-=p->credit_ns; p->credit_ns=0;
            p->debt_ns=deficit>=UINT64_MAX-p->debt_ns ? UINT64_MAX : p->debt_ns+deficit;
        }
        return 0;
    }
    uint64_t surplus=interval-period;
    if (surplus<=p->debt_ns) { p->debt_ns-=surplus; return 0; }
    surplus-=p->debt_ns; p->debt_ns=0;
    /* Valid interval <=40ms and credit <period bound this addition. */
    const uint64_t credit=p->credit_ns+surplus;
    unsigned count=(unsigned)(credit/period);
    p->credit_ns=credit%period;
    return count;
}
/* Caller reports every real guest present exactly once, using its immutable
 * monotonic guest anchor. ACTIVE is 1. Every other state (including an epoch
 * warmup/reset) discards all count evidence; no old credit crosses epochs.
 * Return value is a maximum number of attempts, not a promise of ready pixels
 * or permission to manufacture a display slot. Unused grants are forfeited. */
static inline unsigned fg_adaptive_plan_outputs_policy(fg_adaptive_plan *p,
        uint64_t guest_present_ns,uint64_t refresh_ns,unsigned state,unsigned output_hz,
        unsigned retain_short_intervals) {
    const uint64_t period=fg_output_period(output_hz,refresh_ns);
    const uint64_t selected_period=period==refresh_ns ? 0 : period;
    if (state!=FG_ADAPTIVE_ACTIVE || !guest_present_ns ||
        !period) {
        fg_adaptive_plan_reset(p);
        return 0;
    }
    if (!p->last_present_ns || p->refresh_ns!=refresh_ns || p->output_period_ns!=selected_period ||
            p->retain_short_intervals!=retain_short_intervals) {
        *p=(fg_adaptive_plan){.last_present_ns=guest_present_ns,.refresh_ns=refresh_ns,
            .output_period_ns=selected_period,.retain_short_intervals=retain_short_intervals};
        return 0;
    }
    if (guest_present_ns<=p->last_present_ns) {
        fg_adaptive_plan_reset(p);
        return 0;
    }
    const uint64_t previous=p->last_present_ns;
    const uint64_t interval=guest_present_ns-previous;
    if (interval>FG_ADAPTIVE_MAX_INTERVAL_NS) {
        fg_adaptive_plan_reset(p);
        return 0;
    }
    if (interval<=period && !retain_short_intervals) {
        /* At/above the output target has no uncovered slot demand. This real may anchor
         * a later fresh interval, but contributes no sample or saved credit. */
        *p=(fg_adaptive_plan){.last_present_ns=guest_present_ns,.refresh_ns=refresh_ns,
            .output_period_ns=selected_period};
        return 0;
    }
    p->last_present_ns=guest_present_ns;
    p->interval_ns=p->samples ? p->interval_ns+0.08*((double)interval-p->interval_ns) :
        (double)interval;
    if (p->samples<FG_ADAPTIVE_PLAN_MIN_SAMPLES) p->samples++;
    const double ratio=p->interval_ns/(double)period;
    unsigned demand=ratio<=1 ? 0 : ratio>FG_ADAPTIVE_PLAN_CAPACITY ? FG_ADAPTIVE_PLAN_CAPACITY :
        (unsigned)ceil(ratio)-1;
    if (demand>p->ceiling) {
        p->down_reads=0;
        if (!p->up_since_ns) { p->up_since_ns=previous; p->up_floor=demand; }
        else if (demand<p->up_floor) p->up_floor=demand;
        if (p->samples>=FG_ADAPTIVE_PLAN_MIN_SAMPLES &&
            guest_present_ns-p->up_since_ns>=FG_ADAPTIVE_PLAN_UP_NS) {
            p->ceiling=p->up_floor;
            p->up_since_ns=0; p->up_floor=0;
        }
    } else {
        p->up_since_ns=0; p->up_floor=0;
        if (demand<p->ceiling) {
            if (++p->down_reads>=FG_ADAPTIVE_PLAN_DOWN_READS) {
                p->ceiling=demand; p->down_reads=0;
            }
        } else p->down_reads=0;
    }
    /* EMA/qualification can only reduce work. Neural short intervals still
     * update that evidence, and sustained fast output can lower ceiling to
     * zero, requiring the usual upward qualification when demand returns. */
    unsigned count;
    if (retain_short_intervals) count=fg_adaptive_plan_charge_neural(p,interval,period);
    else {
        /* Original positive-only policy: the earlier short-interval branch
         * guarantees interval >period and a bounded positive remainder. */
        const uint64_t credit=p->credit_ns+(interval-period);
        count=(unsigned)(credit/period);
        p->credit_ns=credit%period;
    }
    if (p->samples<FG_ADAPTIVE_PLAN_MIN_SAMPLES) return 0;
    if (count>p->ceiling) count=p->ceiling;
    /* ceil(interval/refresh)-1 without float rounding or addition overflow. */
    const unsigned horizon=(unsigned)((interval-1)/refresh_ns);
    if (count>horizon) count=horizon;
    if (count>FG_ADAPTIVE_PLAN_CAPACITY) count=FG_ADAPTIVE_PLAN_CAPACITY;
    return count;
}
static inline unsigned fg_adaptive_plan_outputs_target(fg_adaptive_plan *p,
        uint64_t guest_present_ns,uint64_t refresh_ns,unsigned state,unsigned output_hz) {
    return fg_adaptive_plan_outputs_policy(p,guest_present_ns,refresh_ns,state,output_hz,0);
}
/* Only explicit neural Adaptive profiles call this entry point. Fixed-factor
 * and QCOM/Original policies retain their existing short-interval behavior. */
static inline unsigned fg_adaptive_plan_outputs_neural(fg_adaptive_plan *p,
        uint64_t guest_present_ns,uint64_t refresh_ns,unsigned state,unsigned output_hz) {
    return fg_adaptive_plan_outputs_policy(p,guest_present_ns,refresh_ns,state,output_hz,1);
}
static inline unsigned fg_adaptive_plan_outputs(fg_adaptive_plan *p,
        uint64_t guest_present_ns,uint64_t refresh_ns,unsigned state) {
    return fg_adaptive_plan_outputs_target(p,guest_present_ns,refresh_ns,state,0);
}
