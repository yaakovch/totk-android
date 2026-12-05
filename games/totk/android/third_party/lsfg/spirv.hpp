/* MIT. Native shader-set resource mapping and binding adaptation follows
 * Bloodframe f4ac713aef58d9403a136e179b3b0d163d85eb66, android/bb_spirv.cpp.
 * Copyright (c) 2026 ducvd89. No proprietary shader bytes are included. */
#pragma once
#include <array>
#include <cstdint>
#include <string>
#include <vector>

// Validates the supported resource interface and renumbers per-class bindings
// to the consecutive layout used by this backend. This is NOT a general
// SPIR-V validator; the Vulkan driver still validates/compiles the module.
// On rejection, bytes are unchanged. Expected counts: UBO, sampler, sampled
// image, storage image. Inputs are bounded before reaching this function.
std::string lsfg_prepare_spirv(std::vector<uint8_t>& bytes, bool half,
    uint32_t enabled_features, const std::array<unsigned,4>& expected_bindings);
