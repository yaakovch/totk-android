/* CPU-only observation before destructive generated-output completion.
 * READY permits the existing completion checks; it never authorizes display.
 * PENDING retains all GPU/source ownership and the present job's empty result.
 * Every wait belongs to the presenter and its immutable publication deadline. */
#pragma once
#include <stdint.h>

enum {
    VK_FG_COMPLETION_READY, VK_FG_COMPLETION_PENDING, VK_FG_COMPLETION_REFUSED
};
enum {
    VK_FG_COMPLETION_NONE, VK_FG_COMPLETION_UNSEALED,
    VK_FG_COMPLETION_GPU_PENDING, VK_FG_COMPLETION_EXTERNAL_PENDING,
    VK_FG_COMPLETION_FINALIZE_PENDING, VK_FG_COMPLETION_IDENTITY,
    VK_FG_COMPLETION_INVALID, VK_FG_COMPLETION_OVERLOAD,
    VK_FG_COMPLETION_OUTPUT_STATE
};
typedef struct {
    unsigned state, reason;
    uint64_t frame, ticket; /* exact interval last ticket; zero until sealed */
    unsigned external_pending;
} vk_fg_completion_probe;
