/* MIT. One-real-interval presentation delay for interpolation, not prediction.
 * CPU policy only. Held indices remain renderer-owned/busy until returned. */
#pragma once
#include <stdint.h>
typedef struct {
    int held,eligible;
    uint64_t frame,epoch,window;
} fg_neural_retention;
typedef struct { int release,interpolate; } fg_neural_pair;
static inline fg_neural_pair fg_neural_retain(fg_neural_retention *p,int index,
        uint64_t frame,uint64_t epoch,uint64_t window,int eligible) {
    fg_neural_pair pair={p->held,0};
    pair.interpolate=p->held>=0 && p->eligible && eligible && epoch &&
        p->epoch==epoch && p->window==window && frame>p->frame && frame-p->frame==1;
    *p=(fg_neural_retention){index,eligible,frame,epoch,window};
    return pair;
}
static inline int fg_neural_leave(fg_neural_retention *p) {
    int index=p->held; *p=(fg_neural_retention){.held=-1}; return index;
}
