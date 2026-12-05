/* MIT. Private same-device ABI; renderer owns all submissions, outputs and covering tickets. */
#pragma once
#include <stdint.h>
#include <vulkan/vulkan_core.h>
#ifdef __cplusplus
extern "C" {
#endif
enum { TOTK_MAKO_TIMESTAMPS = 2, TOTK_MAKO_MAX_OUTPUTS = 3 };
typedef struct { VkImage image; VkImageView view; VkFormat format; } totk_mako_image;
/* model_directory contains immutable MAKO-FG V1.24 weights.bin and transport.spv.
 * Both payloads are validated against pinned SHA-256 before any Vulkan work.
 * Input RGBA8/BGRA8 UNORM and SDR RGBA16F are accepted; no HDR tone mapping or
 * implicit sRGB decoding is performed here. Outputs must be RGBA8 UNORM.
 * half_enabled is true only if the host enabled shaderFloat16 on this VkDevice.
 * All API calls must be serialized; the device and instance remain host-owned. */
int totk_mako_initialize(PFN_vkGetInstanceProcAddr loader, VkInstance instance,
    VkPhysicalDevice physical, VkDevice device, const char *model_directory,
    int performance, float flow, int half_enabled, char error[256]);
int totk_mako_context(totk_mako_image previous, totk_mako_image current,
    totk_mako_image output, uint32_t width, uint32_t height, int32_t *context, char error[256]);
int totk_mako_context_batch(totk_mako_image previous, totk_mako_image current,
    const totk_mako_image *outputs, uint32_t count, uint32_t width, uint32_t height,
    int32_t *context, char error[256]);
/* Rebind/retire only after ALL covering GPU work, including output readers, has retired. */
int totk_mako_rebind(int32_t context, totk_mako_image previous, totk_mako_image current, char error[256]);
void totk_mako_retire(int32_t context);
/* No submit, wait, resource allocation or descriptor update. Same-pair batch amortizes the
 * motion search. Phases must be finite and strictly increasing in [0,1], count 1..3.
 * Source images enter/leave SHADER_READ_ONLY_OPTIMAL. Outputs are RGBA8; first entry
 * is UNDEFINED, then GENERAL. Outputs leave GENERAL, readable by shaders/transfers.
 * Query pool is optional; if supplied the caller resets/owns two timestamp entries.
 * Abandoned recording invalidates the context; retire it rather than reusing its layouts. */
int totk_mako_record(int32_t context, VkCommandBuffer commands, float phase,
    VkQueryPool timestamps, char error[256]);
int totk_mako_record_batch(int32_t context, VkCommandBuffer commands, const float *phases,
    uint32_t count, VkQueryPool timestamps, char error[256]);
/* Incremental siblings share the immutable pair's motion/mask. First successful
 * call records analysis + synthesis, later calls only phase-specific synthesis.
 * Output indices must be unique, phases strictly increasing. All calls must be
 * submitted in recording order to the same host queue. A rebind (even with the
 * same image handles) starts a new capture generation and clears cached motion.
 * The host pins the context through issuance AND every downstream output reader. */
int totk_mako_record_phase(int32_t context, VkCommandBuffer commands, uint32_t output,
    float phase, VkQueryPool timestamps, char error[256]);
/* Explicitly poison a context after an unsubmitted recorded CB is abandoned.
 * No further record/rebind is allowed; retire after all earlier work/readers. */
int totk_mako_abandon(int32_t context, char error[256]);
int totk_mako_precision(int32_t context); /* 1: FP16 motion/FP32 blend; 0: FP32; -1: missing context. */
const char *totk_mako_notices(void);
/* All contexts must have retired first; does not destroy any host Vulkan handle. */
int totk_mako_shutdown(char error[256]);
#ifdef __cplusplus
}
#endif
