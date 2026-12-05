/* MIT. Neural-only predictive child admission. Actual publication still uses
 * fg_budget_completed() on the complete current interval. No driver calls,
 * waits, heap storage, fabricated zero costs or changes to ordinary accounting. */
#pragma once
#include "framegen_budget.h"

/* Both neural engines are scheduled at up to three children per retained pair. */
enum { FG_NEURAL_BUDGET_CHILDREN=3 };
typedef struct { uint64_t first,last; int fresh; } fg_neural_budget_range;
typedef struct {
    uint64_t frame;
    unsigned count,fresh,reused;
    int audited,valid;
    double fresh_ms,reused_ms;
    fg_neural_budget_range child[FG_NEURAL_BUDGET_CHILDREN];
} fg_neural_budget_interval;
typedef struct {
    fg_neural_budget_interval interval[FG_BUDGET_FRAMES];
    uint64_t frame;
    unsigned requested,admitted,committed,fresh_samples,reused_samples;
    double fresh_ms,reused_ms;
    fg_budget_decision decision;
} fg_neural_budget_policy;

/* Only immutable complete frames authenticate samples. A child receipt spans
 * ALL its Vulkan submits, including model, composite, post and final copy.
 * Every synthetic ticket must occur in exactly one receipt. Samples are kept
 * even if that frame exceeded the publication ceiling: they teach a smaller
 * future group how much work costs, without accepting the overloaded frame. */
static inline void fg_neural_budget_audit(const fg_budget_policy *p,
        fg_neural_budget_policy *n) {
    for (unsigned i=0;i<FG_BUDGET_FRAMES;++i) {
        fg_neural_budget_interval *c=&n->interval[i];
        if (!c->frame || c->audited || c->frame>p->last_frame) continue;
        const fg_budget_frame *f=&p->frames[i];
        if (f->frame==c->frame && f->status==FG_BUDGET_PENDING) continue;
        c->audited=1;
        c->valid=f->frame==c->frame && f->status==FG_BUDGET_VALID && f->synthetic &&
            c->count>0 && c->count<=FG_NEURAL_BUDGET_CHILDREN && f->first &&
            f->last>=f->first && f->last-f->first<FG_BUDGET_SLOTS;
        double total=0;
        unsigned covered=0,classified=0;
        for (unsigned j=0;c->valid && j<c->count;++j) {
            const fg_neural_budget_range *r=&c->child[j];
            if (!r->first || r->last<r->first || r->last-r->first>=FG_BUDGET_SLOTS ||
                    r->first<f->first || r->last>f->last ||
                    (j && r->first<=c->child[j-1].last)) { c->valid=0; break; }
            double ms=0;
            for (uint64_t ticket=r->first;;++ticket) {
                const fg_budget_slot *s=&p->slots[ticket%FG_BUDGET_SLOTS];
                if (s->ticket!=ticket || s->measured!=1 || !s->synthetic ||
                        !isfinite(s->ms) || s->ms<0) { c->valid=0; break; }
                ms+=s->ms;
                ++covered;
                if (ticket==r->last) break;
            }
            if (!c->valid || !isfinite(ms) || ms<=0) { c->valid=0; break; }
            total+=ms;
            if (r->fresh) { ++c->fresh; if (ms>c->fresh_ms) c->fresh_ms=ms; }
            else { ++c->reused; if (ms>c->reused_ms) c->reused_ms=ms; }
        }
        /* Equality of milliseconds alone cannot authenticate a missing
         * zero-duration submit. Verify exact coverage of all synthetic tickets. */
        if (c->valid) for (uint64_t ticket=f->first;;++ticket) {
            const fg_budget_slot *s=&p->slots[ticket%FG_BUDGET_SLOTS];
            if (s->ticket!=ticket || s->measured!=1) { c->valid=0; break; }
            classified+=!!s->synthetic;
            if (ticket==f->last) break;
        }
        if (covered!=classified || !isfinite(total) || !isfinite(f->incremental_ms) ||
                fabs(total-f->incremental_ms)>fmax(1e-6,fabs(f->incremental_ms)*1e-6)) c->valid=0;
    }
}

/* Compute a count before selecting presentation slots, so one admitted child
 * is a midpoint rather than the first quarter of an unaffordable 4x plan.
 * Fresh real p90/newest and feedback gates remain. Historical GROUP cost is
 * replaced by authenticated per-child costs, never divided by group size:
 * a cached MAKO first child is A+B, while a later child can cost only B.
 * Maxima within the same 32-frame window bound the two classes separately.
 * An unknown reused class uses fresh cost. No fresh-class history grants at
 * most one explicitly unestimated probe, with the existing 30-tick rate limit. */
static inline unsigned fg_neural_budget_plan(const fg_budget_policy *p,
        fg_neural_budget_policy *n,uint64_t frame,unsigned requested,int reuse) {
    n->frame=frame; n->requested=requested>FG_NEURAL_BUDGET_CHILDREN ? FG_NEURAL_BUDGET_CHILDREN:requested;
    n->admitted=n->committed=n->fresh_samples=n->reused_samples=0;
    n->fresh_ms=n->reused_ms=NAN;
    fg_budget_decision d=fg_budget_admit(p,frame);
    n->decision=d;
    if (!n->requested || d.status==FG_BUDGET_MISSING ||
            d.reason==FG_BUDGET_REASON_RESERVED || d.reason==FG_BUDGET_REASON_FEEDBACK ||
            !isfinite(d.real_ms) || d.real_ms<=0) return 0;
    const fg_budget_frame *newest=&p->frames[d.newest_real_frame%FG_BUDGET_FRAMES];
    if (newest->frame!=d.newest_real_frame || newest->status!=FG_BUDGET_VALID ||
            !isfinite(newest->real_ms) || newest->real_ms<=0) return 0;
    if (newest->real_ms>d.real_ms) {
        d.real_ms=newest->real_ms; d.frame=newest->frame; d.first=newest->first; d.last=newest->last;
    }
    d.status=FG_BUDGET_OVERLOAD; d.reason=FG_BUDGET_REASON_REAL;
    d.incremental_ms=d.total_ms=d.margin_ms=NAN;
    if (d.real_ms>=FG_BUDGET_TARGET_MS) { n->decision=d; return 0; }
    d.incremental_samples=0; d.newest_incremental_frame=0;
    /* The prediction can combine different class maxima, so do not label it
     * with the ordinary policy's unrelated whole-group p90 ticket range. */
    d.incremental_frame=d.incremental_first=d.incremental_last=0;
    for (unsigned age=1;age<=FG_BUDGET_WINDOW && age<frame;++age) {
        uint64_t id=frame-age;
        const fg_neural_budget_interval *c=&n->interval[id%FG_BUDGET_FRAMES];
        const fg_budget_frame *f=&p->frames[id%FG_BUDGET_FRAMES];
        if (c->frame!=id || !c->audited || !c->valid ||
                f->frame!=id || f->status!=FG_BUDGET_VALID || !f->synthetic) continue;
        ++d.incremental_samples;
        if (!d.newest_incremental_frame) d.newest_incremental_frame=id;
        if (c->fresh && isfinite(c->fresh_ms) && c->fresh_ms>0) {
            if (!n->fresh_samples++ || c->fresh_ms>n->fresh_ms) n->fresh_ms=c->fresh_ms;
        }
        if (c->reused && isfinite(c->reused_ms) && c->reused_ms>0) {
            if (!n->reused_samples++ || c->reused_ms>n->reused_ms) n->reused_ms=c->reused_ms;
        }
    }
    d.probe=!n->fresh_samples;
    if (d.probe) {
        d.reason=FG_BUDGET_REASON_PROBE_RATE;
        if (p->last_probe && (frame<p->last_probe || frame-p->last_probe<FG_BUDGET_PROBE_INTERVAL)) {
            d.retry_frame=fg_budget_after(p->last_probe,FG_BUDGET_PROBE_INTERVAL);
            n->decision=d; return 0;
        }
        n->admitted=1; /* Unknown model work is not zero-cost permission for siblings. */
    } else {
        if (!reuse || !n->reused_samples) n->reused_ms=n->fresh_ms;
        d.probe=0; d.retry_frame=0;
        d.stale_incremental=frame-d.newest_incremental_frame>FG_BUDGET_MAX_AGE;
        d.reason=FG_BUDGET_REASON_ESTIMATE;
        d.incremental_ms=n->fresh_ms; d.total_ms=d.real_ms+d.incremental_ms;
        d.margin_ms=FG_BUDGET_TICK_MS-d.total_ms;
        for (unsigned count=1;count<=n->requested;++count) {
            double incremental=n->fresh_ms+(count-1)*n->reused_ms;
            if (!isfinite(incremental) || d.real_ms+incremental>FG_BUDGET_TARGET_MS) break;
            n->admitted=count; d.incremental_ms=incremental;
            d.total_ms=d.real_ms+incremental; d.margin_ms=FG_BUDGET_TICK_MS-d.total_ms;
        }
    }
    if (n->admitted) { d.status=FG_BUDGET_ACCEPT; d.reason=FG_BUDGET_REASON_NONE; }
    n->decision=d;
    return n->admitted;
}

/* Recheck immediately before each record. Planning cannot consume a scarce
 * probe or reserve a frame whose model recording later fails. */
static inline int fg_neural_budget_can_start(const fg_budget_policy *p,
        const fg_neural_budget_policy *n,uint64_t frame) {
    return frame && n->frame==frame && n->decision.status==FG_BUDGET_ACCEPT &&
        n->committed<n->admitted && (n->committed ?
            p->last_reserved==frame && p->reserved_frames[frame%FG_BUDGET_FRAMES]==frame :
            p->last_reserved<frame) &&
        (!p->cooldown_until || (p->cooldown_until!=UINT64_MAX && frame>=p->cooldown_until));
}

/* Successful SUBMISSION authenticates count and classification. Missing,
 * duplicate, overlapping or unplanned receipts cannot create free samples. */
static inline int fg_neural_budget_charge(fg_budget_policy *p,
        fg_neural_budget_policy *n,uint64_t frame,uint64_t first,uint64_t last,int fresh) {
    if (!frame || n->frame!=frame || n->decision.status!=FG_BUDGET_ACCEPT ||
            n->admitted>FG_NEURAL_BUDGET_CHILDREN || n->committed>=n->admitted || !first ||
            first<=p->last_ticket || last<first || last-first>=FG_BUDGET_SLOTS) return 0;
    fg_neural_budget_interval *c=&n->interval[frame%FG_BUDGET_FRAMES];
    if (c->frame!=frame) {
        if (c->frame && (!c->audited || c->frame>frame)) return 0;
        *c=(fg_neural_budget_interval){.frame=frame};
    }
    if (c->audited || c->count!=n->committed || c->count>=FG_NEURAL_BUDGET_CHILDREN ||
            (c->count && first<=c->child[c->count-1].last)) return 0;
    if (!n->committed) {
        if (p->last_reserved>=frame) return 0;
        (void)fg_budget_reserve_decision(p,frame,n->decision);
    } else if (p->last_reserved!=frame || p->reserved_frames[frame%FG_BUDGET_FRAMES]!=frame) return 0;
    c->child[c->count++]=(fg_neural_budget_range){first,last,!!fresh};
    ++n->committed;
    return 1;
}
