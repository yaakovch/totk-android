/* Bounded failure diagnostics, never submission or retirement authority.
 * A source records its raw replay command buffer; the queue records the
 * actual submitted list and fence, independently of predicted ticket labels. */
#pragma once
#include <stdint.h>

enum { VK_SUBMIT_TRACE_WATCHES=4 };
typedef struct {
    uint64_t frame,epoch,expected_ticket,record_generation;
    uintptr_t command_buffer,queue_fence;
    unsigned record_slot,record_primaries,record_matches;
    uint64_t seal_ticket,queue_ticket,queue_generation,queue_replay_until;
    unsigned seal_slot,seal_primaries,seal_matches,queue_slot,queue_commands,queue_matches;
    int queue_result;
    unsigned fence_waits,fence_matches,published,reused;
    uint64_t first_reuse_done,first_reuse_reserved,first_reuse_until;
    uint64_t current_generation,current_slot_ticket,current_done,current_queued,current_reserved,current_until;
} vk_submit_trace;
/* Recording owner, after the raw endpoint write. Replaces only this source's
 * diagnostic watch; the source's normal ref/fence rules own its lifetime. */
void vk_submit_trace_watch(unsigned source,uint64_t frame,uint64_t epoch,uintptr_t command_buffer);
/* Failure-only copied observation. No Vulkan call, wait, mutation or log. */
int vk_submit_trace_read(unsigned source,uint64_t frame,uint64_t epoch,vk_submit_trace *out);
