// MIT. Bloodframe's independent MAKO-FG runtime, adapted for renderer-owned submissions.
#pragma once
#include "model.hpp"
#include <volk.h>
#include <array>
#include <memory>
#include <span>

namespace Bloodframe::Mako {
void check(VkResult result, const char* operation);
struct Frame { VkImage image; VkImageView view; };
struct Options {
    float flow = 0.5f;
    bool performance = true;
    // The host must have enabled shaderFloat16 when creating the borrowed VkDevice.
    bool half = false;
    bool overlayMask = true;
};
class Runtime {
public:
    Runtime(VkPhysicalDevice physical, VkDevice device, const Model& model,
            uint32_t width, uint32_t height, std::array<Frame, 2> inputs,
            std::span<const Frame> outputs, const Options& options);
    ~Runtime();
    Runtime(const Runtime&) = delete;
    Runtime& operator=(const Runtime&) = delete;
    // Call only after all submitted commands and output readers using this context have retired.
    void rebind(std::array<Frame, 2> inputs);
    // Both source images enter/leave SHADER_READ_ONLY_OPTIMAL. Distinct RGBA8 outputs enter
    // UNDEFINED on first use, GENERAL thereafter, and leave GENERAL with readable writes.
    // Allocations, descriptor updates, submits and waits are never performed here.
    // If this recording is abandoned, destroy the context after all prior work retires.
    void recordPair(VkCommandBuffer commands, std::span<const float> phases, VkQueryPool queries);
    // One immutable source pair, separate ordered child submissions. The first
    // phase computes motion; later phases reuse it. Rebind starts a new pair,
    // even when its VkImage handles are unchanged. Each output is written once.
    void recordPhase(VkCommandBuffer commands, uint32_t output, float phase, VkQueryPool queries);
    // The caller discarded a recorded command buffer. Its speculative layouts
    // are no longer reusable; this context must be retired after prior readers.
    void abandon();
    [[nodiscard]] bool halfPrecision() const;
private:
    void record(VkCommandBuffer commands, std::span<const float> phases,
        uint32_t firstOutput, bool analysis, VkQueryPool queries);
    struct Impl;
    std::unique_ptr<Impl> impl;
};
}
