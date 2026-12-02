/* MIT. Actual-release cap, independent of presenter buffer lead or phase.
 * The consumer calls AFTER every texture/GPU wait, sleeps until the returned
 * deadline, then stores the actual monotonic time observed AFTER that sleep.
 * Preserve that last actual release across refresh changes and temporal resets;
 * a stale planned deadline is never release authority or catch-up credit.
 */
#pragma once
#include <stdint.h>
#include "framegen_output.h"

#define FG_ADAPTIVE_PACE_MIN_INTERVAL_NS UINT64_C(16666667)
static inline uint64_t fg_adaptive_pace_deadline_cap(uint64_t last_actual_release_ns,
        uint64_t now_ns,uint64_t refresh_ns,unsigned real_cap_hz) {
    if (!last_actual_release_ns) return now_ns;
    if (real_cap_hz<30 || real_cap_hz>60) real_cap_hz=60;
    const uint64_t minimum=(UINT64_C(1000000000)+real_cap_hz-1)/real_cap_hz;
    const uint64_t interval=refresh_ns>minimum ? refresh_ns : minimum;
    const uint64_t deadline=last_actual_release_ns>UINT64_MAX-interval ?
        UINT64_MAX : last_actual_release_ns+interval;
    return deadline>now_ns ? deadline : now_ns;
}
static inline uint64_t fg_adaptive_pace_deadline(uint64_t last_actual_release_ns,
        uint64_t now_ns,uint64_t refresh_ns) {
    return fg_adaptive_pace_deadline_cap(last_actual_release_ns,now_ns,refresh_ns,60);
}
