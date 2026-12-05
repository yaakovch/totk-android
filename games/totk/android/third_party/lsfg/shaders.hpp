/* MIT. Loads shaders solely from the user's DLL; never stores derived files. */
#pragma once
#include <cstdint>
#include <functional>
#include <string>
#include <vector>
// These bits describe features ENABLED on the borrowed VkDevice, not merely
// physical-device support. The v1 entry point intentionally keeps DXBC.
enum : uint32_t {
    LSFG_SHADER_FLOAT16 = 1u,
    LSFG_SHADER_STORAGE_EXTENDED_FORMATS = 2u,
    LSFG_SHADER_STORAGE_WRITE_WITHOUT_FORMAT = 4u,
};
enum class LsfgShaderSet { HalfSpirv = 0, FullSpirv = 1, Dxbc = 2 };
struct LsfgShaders {
    std::function<std::vector<uint8_t>(const std::string&)> load;
    LsfgShaderSet set{LsfgShaderSet::Dxbc};
    std::string reason;
};
LsfgShaders lsfg_user_shader_set(const char *path, bool performance,
    uint32_t enabled_features, bool prefer_half,
    LsfgShaderSet first = LsfgShaderSet::HalfSpirv);
const char *lsfg_shader_set_name(LsfgShaderSet set);
std::function<std::vector<uint8_t>(const std::string&)> lsfg_user_shaders(const char *path, bool performance = false);
