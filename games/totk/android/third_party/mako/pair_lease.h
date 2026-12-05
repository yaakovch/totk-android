/* MIT. Shared by the renderer bridge and its GPU ownership fixture.
 * Serial numbers identify captured contents, never reusable VkImage handles.
 * The recording owner holds issuing until it has attempted every sibling;
 * each child then pins the pair through its final downstream-reader ticket. */
#pragma once
#include <stdint.h>
#include <string.h>

enum { TOTK_MAKO_PAIR_OUTPUTS = 3, TOTK_MAKO_PAIR_CAPACITY = 3 };
typedef struct {
    uint64_t previous, current;
    uint64_t ticket[TOTK_MAKO_PAIR_OUTPUTS];
    unsigned used, pending, issuing, poisoned;
} totk_mako_pair_lease;

static inline int totk_mako_pair_idle(const totk_mako_pair_lease *p) {
    return !p->issuing && !p->pending;
}
static inline int totk_mako_pair_matches(const totk_mako_pair_lease *p,
        uint64_t previous,uint64_t current) {
    return !p->poisoned && p->previous==previous && p->current==current;
}
static inline int totk_mako_pair_begin(totk_mako_pair_lease *p,
        uint64_t previous,uint64_t current) {
    if (!previous || previous>=current || !totk_mako_pair_idle(p) || p->poisoned)
        return 0;
    memset(p,0,sizeof *p); p->previous=previous; p->current=current; p->issuing=1;
    return 1;
}
static inline int totk_mako_pair_recorded(totk_mako_pair_lease *p,unsigned output) {
    if (!p->issuing || p->poisoned || output!=p->used || output>=TOTK_MAKO_PAIR_OUTPUTS)
        return 0;
    p->used++; p->pending|=1u<<output;
    return 1;
}
static inline int totk_mako_pair_submitted(totk_mako_pair_lease *p,unsigned output,uint64_t ticket) {
    if (output>=p->used || !(p->pending&(1u<<output)) || p->ticket[output] || !ticket) return 0;
    p->ticket[output]=ticket; return 1;
}
static inline int totk_mako_pair_retired(totk_mako_pair_lease *p,unsigned output,uint64_t completed) {
    if (output>=p->used || !(p->pending&(1u<<output)) ||
            !p->ticket[output] || completed<p->ticket[output]) return 0;
    p->pending&=~(1u<<output); return 1;
}
static inline void totk_mako_pair_end(totk_mako_pair_lease *p) { p->issuing=0; }
static inline int totk_mako_pair_abandon(totk_mako_pair_lease *p,unsigned output) {
    if (output>=p->used || !(p->pending&(1u<<output)) || p->ticket[output]) return 0;
    p->poisoned=1; p->issuing=0; p->pending&=~(1u<<output);
    return 1;
}
