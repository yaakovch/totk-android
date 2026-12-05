/* MIT. Isolated volk dispatch, borrowed Vulkan handles, no queue submission. */
#include <volk.h>
#include "api.h"
#include "runtime.hpp"
#include <cstdio>
#include <limits>
#include <optional>
#include <unordered_map>

#define API extern "C" __attribute__((visibility("default")))
namespace {
using namespace Bloodframe::Mako;
struct State { VkPhysicalDevice physical{}; VkDevice device{}; Model model; Options options; };
std::optional<State> state;
std::unordered_map<int32_t, std::unique_ptr<Runtime>> contexts;
int32_t nextContext = 1;
int fail(char error[256], const std::exception& e) {
    if (error) std::snprintf(error, 256, "%s", e.what());
    return 0;
}
Frame input(totk_mako_image image) {
    if (!image.image || !image.view || (image.format != VK_FORMAT_R8G8B8A8_UNORM &&
        image.format != VK_FORMAT_B8G8R8A8_UNORM &&
        image.format != VK_FORMAT_R16G16B16A16_SFLOAT))
        throw std::runtime_error("MAKO requires sampled RGBA8/BGRA8 UNORM or SDR RGBA16F inputs");
    return {image.image, image.view};
}
std::array<Frame, 2> pair(totk_mako_image previous, totk_mako_image current) {
    if (previous.image == current.image)
        throw std::runtime_error("MAKO source images must be distinct snapshots");
    return {input(previous), input(current)};
}
}
API int totk_mako_initialize(PFN_vkGetInstanceProcAddr loader, VkInstance instance,
        VkPhysicalDevice physical, VkDevice device, const char *modelDirectory,
        int performance, float flow, int halfEnabled, char error[256]) {
    try {
        if (!contexts.empty()) throw std::runtime_error("MAKO contexts must retire before reinitialization");
        if (!loader || !instance || !physical || !device || !modelDirectory || !*modelDirectory)
            throw std::runtime_error("MAKO shared device or model directory unavailable");
        if (!std::isfinite(flow) || flow < 0.25f || flow > 1.f)
            throw std::runtime_error("MAKO flow scale must be between 0.25 and 1");
        Model model = readModel(modelDirectory);
        volkInitializeCustom(loader); volkLoadInstance(instance); volkLoadDevice(device);
        State next; next.physical = physical; next.device = device; next.model = std::move(model);
        next.options.flow = flow; next.options.performance = performance != 0;
        next.options.half = halfEnabled != 0;
        state = std::move(next);
        if (error) error[0] = 0;
        return 1;
    } catch (const std::exception& e) { return fail(error, e); }
}
API int totk_mako_context_batch(totk_mako_image previous, totk_mako_image current,
        const totk_mako_image *outputs, uint32_t count, uint32_t width, uint32_t height,
        int32_t *context, char error[256]) {
    try {
        if (!state) throw std::runtime_error("MAKO shared device unavailable");
        if (!context || !outputs || count < 1 || count > TOTK_MAKO_MAX_OUTPUTS)
            throw std::runtime_error("MAKO needs one to three output images");
        auto inputs = pair(previous, current);
        std::array<Frame, TOTK_MAKO_MAX_OUTPUTS> frames{};
        for (uint32_t i = 0; i < count; ++i) {
            if (!outputs[i].image || !outputs[i].view || outputs[i].format != VK_FORMAT_R8G8B8A8_UNORM)
                throw std::runtime_error("MAKO V1.24 outputs require RGBA8 storage images");
            if (outputs[i].image == previous.image || outputs[i].image == current.image)
                throw std::runtime_error("MAKO output must not alias a source");
            for (uint32_t j = 0; j < i; ++j)
                if (outputs[i].image == outputs[j].image)
                    throw std::runtime_error("MAKO outputs must be distinct images");
            frames[i] = {outputs[i].image, outputs[i].view};
        }
        if (nextContext == std::numeric_limits<int32_t>::max())
            throw std::runtime_error("MAKO context identifier exhausted");
        auto runtime = std::make_unique<Runtime>(state->physical, state->device, state->model,
            width, height, inputs, std::span(frames).first(count), state->options);
        const int32_t id = nextContext++;
        contexts.emplace(id, std::move(runtime)); *context = id;
        return 1;
    } catch (const std::exception& e) { return fail(error, e); }
}
API int totk_mako_context(totk_mako_image previous, totk_mako_image current, totk_mako_image output,
        uint32_t width, uint32_t height, int32_t *context, char error[256]) {
    return totk_mako_context_batch(previous, current, &output, 1, width, height, context, error);
}
API int totk_mako_rebind(int32_t context, totk_mako_image previous, totk_mako_image current, char error[256]) {
    try { contexts.at(context)->rebind(pair(previous, current)); return 1; }
    catch (const std::exception& e) { return fail(error, e); }
}
API void totk_mako_retire(int32_t context) { contexts.erase(context); }
API int totk_mako_record_batch(int32_t context, VkCommandBuffer commands, const float *phases,
        uint32_t count, VkQueryPool timestamps, char error[256]) {
    try {
        if (!phases || count < 1 || count > TOTK_MAKO_MAX_OUTPUTS)
            throw std::runtime_error("MAKO needs one to three phases");
        contexts.at(context)->recordPair(commands, std::span(phases, count), timestamps);
        return 1;
    } catch (const std::exception& e) { return fail(error, e); }
}
API int totk_mako_record(int32_t context, VkCommandBuffer commands, float phase,
        VkQueryPool timestamps, char error[256]) {
    return totk_mako_record_batch(context, commands, &phase, 1, timestamps, error);
}
API int totk_mako_record_phase(int32_t context, VkCommandBuffer commands, uint32_t output,
        float phase, VkQueryPool timestamps, char error[256]) {
    try { contexts.at(context)->recordPhase(commands, output, phase, timestamps); return 1; }
    catch (const std::exception& e) { return fail(error, e); }
}
API int totk_mako_abandon(int32_t context, char error[256]) {
    try { contexts.at(context)->abandon(); return 1; }
    catch (const std::exception& e) { return fail(error, e); }
}
API int totk_mako_precision(int32_t context) {
    auto it = contexts.find(context);
    return it == contexts.end() ? -1 : int(it->second->halfPrecision());
}
API const char *totk_mako_notices(void) {
    return "Bloodframe independent Android MAKO-FG runtime (MIT), based on ducvd89/bloodframe "
        "f4ac713aef58d9403a136e179b3b0d163d85eb66. MAKO FG V1.24 by Eugenio Segala; "
        "external model/shaders CC BY-NC 4.0, non-commercial research and educational use only. "
        "Original learned blend; independent motion estimator; not the official MAKO runtime.";
}
API int totk_mako_shutdown(char error[256]) {
    if (!contexts.empty()) {
        if (error) std::snprintf(error, 256, "MAKO contexts must retire before shutdown");
        return 0;
    }
    state.reset(); return 1;
}
