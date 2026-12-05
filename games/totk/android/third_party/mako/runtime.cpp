// Bloodframe's experimental Vulkan runtime (MIT): independent motion estimation and overlay
// detection feeding the released MAKO-FG transport shader. No official runtime code is used.
#include "runtime.hpp"
#include "luma_spirv.hpp"
#include "flow_spirv.hpp"
#include "smooth_spirv.hpp"
#include "guide_spirv.hpp"
#include "mask_spirv.hpp"
#include "luma16_spirv.hpp"
#include "flow16_spirv.hpp"
#include "smooth16_spirv.hpp"
#include "mask16_spirv.hpp"
#include <algorithm>
#include <cmath>
#include <string>
#include <vector>

namespace Bloodframe::Mako {
void check(VkResult result, const char* operation) {
    if (result != VK_SUCCESS) throw std::runtime_error(std::string(operation) + " (VkResult " + std::to_string(result) + ")");
}
namespace {
// Motion levels, fine to coarse. Level 0 refines the vectors of level 1 at the same grid size on
// luma of twice the resolution (skipped in performance mode); levels 2.. halve the grid.
constexpr uint32_t Levels = 5;

struct Buffer {
    VkDevice device{};
    VkBuffer handle{};
    VkDeviceMemory memory{};
    VkDeviceSize size{};
    ~Buffer() {
        if (handle) vkDestroyBuffer(device, handle, nullptr);
        if (memory) vkFreeMemory(device, memory, nullptr);
    }
};
struct Image {
    VkDevice device{};
    VkImage handle{};
    VkDeviceMemory memory{};
    VkImageView view{};
    uint32_t width{}, height{};
    ~Image() {
        if (view) vkDestroyImageView(device, view, nullptr);
        if (handle) vkDestroyImage(device, handle, nullptr);
        if (memory) vkFreeMemory(device, memory, nullptr);
    }
};
// The released transport shader's push constants.
struct BlendParams { int32_t width, height, stride, mode, gridWidth, gridHeight, fullWidth, fullHeight; float time; };
static_assert(sizeof(BlendParams) == 36);
// Bloodframe's own shaders.
struct OwnParams { int32_t full[2], grid[2], dst[2], src[2]; int32_t mode, radius; float time, pad; };
static_assert(sizeof(OwnParams) == 48);
constexpr VkDescriptorType blendTypes[] = {VK_DESCRIPTOR_TYPE_STORAGE_IMAGE, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
    VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER,
    VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER};
// 0: destination image, 1-3: sampled images, 4: guidance buffer, 5: mask buffer.
constexpr VkDescriptorType ownTypes[] = {VK_DESCRIPTOR_TYPE_STORAGE_IMAGE, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER,
    VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER,
    VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER};

}
struct Runtime::Impl {
    VkPhysicalDevice physical{};
    VkDevice device{};
    VkDescriptorSetLayout blendSetLayout{}, ownSetLayout{};
    VkPipelineLayout blendLayout{}, ownLayout{};
    VkPipeline luma{}, flow{}, smooth{}, guidePipeline{}, mask{}, blend{};
    VkDescriptorPool descriptors{};
    VkSampler sampler{};
    bool overlayMask = true, half = false, initialized = false;
    bool analysisReady = false, abandoned = false;
    uint32_t phaseOutputs = 0;
    float lastPhase = -1;
    uint32_t first = 0; // finest level in use
    std::array<Frame, 2> inputs{};
    std::array<Frame, 3> outputs{};
    uint32_t width{}, height{}, gw{}, gh{}, outputCount{};
    int32_t coarseRadius{}, lumaTaps{};
    std::array<std::array<uint32_t, 2>, Levels> flowSize{}, lumaSize{};
    std::unique_ptr<Buffer> weights, guide, masks, stats;
    std::array<std::array<std::unique_ptr<Image>, 2>, Levels> lumaImages; // [level][input]
    std::array<std::unique_ptr<Image>, Levels> flowImages;
    std::unique_ptr<Image> smoothImage;
    std::array<std::array<VkDescriptorSet, 2>, Levels> lumaSets{}, flowSets{}; // [level][current input]
    std::array<VkDescriptorSet, 2> maskSets{};
    VkDescriptorSet smoothSet{}, guideSet{};
    std::array<std::array<std::array<VkDescriptorSet, 3>, 2>, 2> blendSets{}; // [previous][current][output]

    ~Impl() {
        // The caller has retired every command that refers to this context and its outputs.
        if (descriptors) vkDestroyDescriptorPool(device, descriptors, nullptr);
        for (VkPipeline pipeline : {luma, flow, smooth, guidePipeline, mask, blend})
            if (pipeline) vkDestroyPipeline(device, pipeline, nullptr);
        if (blendLayout) vkDestroyPipelineLayout(device, blendLayout, nullptr);
        if (ownLayout) vkDestroyPipelineLayout(device, ownLayout, nullptr);
        if (blendSetLayout) vkDestroyDescriptorSetLayout(device, blendSetLayout, nullptr);
        if (ownSetLayout) vkDestroyDescriptorSetLayout(device, ownSetLayout, nullptr);
        if (sampler) vkDestroySampler(device, sampler, nullptr);
    }
    uint32_t memoryType(uint32_t bits, VkMemoryPropertyFlags flags) {
        VkPhysicalDeviceMemoryProperties props; vkGetPhysicalDeviceMemoryProperties(physical, &props);
        for (uint32_t i = 0; i < props.memoryTypeCount; ++i)
            if ((bits & (1u << i)) && (props.memoryTypes[i].propertyFlags & flags) == flags) return i;
        return UINT32_MAX;
    }
    std::unique_ptr<Buffer> buffer(VkDeviceSize size, const void* initial = nullptr) {
        auto b = std::make_unique<Buffer>(); b->device = device; b->size = size;
        VkBufferCreateInfo ci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
        ci.size = size; ci.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT; ci.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
        check(vkCreateBuffer(device, &ci, nullptr, &b->handle), "MAKO buffer");
        VkMemoryRequirements req; vkGetBufferMemoryRequirements(device, b->handle, &req);
        const uint32_t type = memoryType(req.memoryTypeBits, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
        if (type == UINT32_MAX) throw std::runtime_error("MAKO: no coherent host-visible buffer memory");
        VkMemoryAllocateInfo alloc{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO}; alloc.allocationSize = req.size; alloc.memoryTypeIndex = type;
        check(vkAllocateMemory(device, &alloc, nullptr, &b->memory), "MAKO buffer memory");
        check(vkBindBufferMemory(device, b->handle, b->memory, 0), "MAKO bind buffer");
        void* mapped{}; check(vkMapMemory(device, b->memory, 0, size, 0, &mapped), "MAKO map buffer");
        if (initial) std::memcpy(mapped, initial, size); else std::memset(mapped, 0, size);
        vkUnmapMemory(device, b->memory);
        return b;
    }
    std::unique_ptr<Image> image(uint32_t w, uint32_t h, VkFormat format) {
        auto i = std::make_unique<Image>(); i->device = device; i->width = w; i->height = h;
        VkImageCreateInfo ci{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};
        ci.imageType = VK_IMAGE_TYPE_2D; ci.format = format; ci.extent = {w, h, 1}; ci.mipLevels = 1; ci.arrayLayers = 1;
        ci.samples = VK_SAMPLE_COUNT_1_BIT; ci.tiling = VK_IMAGE_TILING_OPTIMAL;
        ci.usage = VK_IMAGE_USAGE_STORAGE_BIT | VK_IMAGE_USAGE_SAMPLED_BIT;
        check(vkCreateImage(device, &ci, nullptr, &i->handle), "MAKO analysis image");
        VkMemoryRequirements req; vkGetImageMemoryRequirements(device, i->handle, &req);
        uint32_t type = memoryType(req.memoryTypeBits, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
        if (type == UINT32_MAX) type = memoryType(req.memoryTypeBits, 0);
        if (type == UINT32_MAX) throw std::runtime_error("MAKO: no image memory type");
        VkMemoryAllocateInfo alloc{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO}; alloc.allocationSize = req.size; alloc.memoryTypeIndex = type;
        check(vkAllocateMemory(device, &alloc, nullptr, &i->memory), "MAKO analysis image memory");
        check(vkBindImageMemory(device, i->handle, i->memory, 0), "MAKO bind analysis image");
        VkImageViewCreateInfo vi{VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO};
        vi.image = i->handle; vi.viewType = VK_IMAGE_VIEW_TYPE_2D; vi.format = format;
        vi.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
        check(vkCreateImageView(device, &vi, nullptr, &i->view), "MAKO analysis image view");
        return i;
    }
    template <size_t N> VkPipeline pipeline(const uint32_t (&words)[N], VkPipelineLayout layout) {
        return pipeline(std::span<const uint32_t>(words, N), layout);
    }
    VkPipeline pipeline(std::span<const uint32_t> words, VkPipelineLayout layout) {
        VkShaderModuleCreateInfo sm{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO}; sm.codeSize = words.size_bytes(); sm.pCode = words.data();
        VkShaderModule module{}; check(vkCreateShaderModule(device, &sm, nullptr, &module), "MAKO shader module");
        VkComputePipelineCreateInfo ci{VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO};
        ci.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
        ci.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT; ci.stage.module = module; ci.stage.pName = "main"; ci.layout = layout;
        VkPipeline result{};
        const auto status = vkCreateComputePipelines(device, VK_NULL_HANDLE, 1, &ci, nullptr, &result);
        vkDestroyShaderModule(device, module, nullptr);
        if (status != VK_SUCCESS) { if (result) vkDestroyPipeline(device, result, nullptr); check(status, "MAKO compute pipeline"); }
        return result;
    }
    VkDescriptorSetLayout setLayout(std::span<const VkDescriptorType> types) {
        std::vector<VkDescriptorSetLayoutBinding> bindings(types.size());
        for (uint32_t i = 0; i < bindings.size(); ++i) bindings[i] = {i, types[i], 1, VK_SHADER_STAGE_COMPUTE_BIT, nullptr};
        VkDescriptorSetLayoutCreateInfo ci{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
        ci.bindingCount = uint32_t(bindings.size()); ci.pBindings = bindings.data();
        VkDescriptorSetLayout layout{}; check(vkCreateDescriptorSetLayout(device, &ci, nullptr, &layout), "MAKO descriptor layout");
        return layout;
    }
    VkPipelineLayout pipelineLayout(VkDescriptorSetLayout set, uint32_t pushBytes) {
        VkPushConstantRange range{VK_SHADER_STAGE_COMPUTE_BIT, 0, pushBytes};
        VkPipelineLayoutCreateInfo ci{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
        ci.setLayoutCount = 1; ci.pSetLayouts = &set; ci.pushConstantRangeCount = 1; ci.pPushConstantRanges = &range;
        VkPipelineLayout layout{}; check(vkCreatePipelineLayout(device, &ci, nullptr, &layout), "MAKO pipeline layout");
        return layout;
    }
    VkDescriptorSet allocate(VkDescriptorSetLayout layout) {
        VkDescriptorSetAllocateInfo ai{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
        ai.descriptorPool = descriptors; ai.descriptorSetCount = 1; ai.pSetLayouts = &layout;
        VkDescriptorSet set{}; check(vkAllocateDescriptorSets(device, &ai, &set), "MAKO allocate descriptors");
        return set;
    }
    void writeImage(VkDescriptorSet set, uint32_t binding, VkDescriptorType type, VkImageView view) {
        VkDescriptorImageInfo info{type == VK_DESCRIPTOR_TYPE_STORAGE_IMAGE ? VK_NULL_HANDLE : sampler, view, VK_IMAGE_LAYOUT_GENERAL};
        VkWriteDescriptorSet w{VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};
        w.dstSet = set; w.dstBinding = binding; w.descriptorCount = 1; w.descriptorType = type; w.pImageInfo = &info;
        vkUpdateDescriptorSets(device, 1, &w, 0, nullptr);
    }
    void writeBuffer(VkDescriptorSet set, uint32_t binding, const Buffer& b) {
        VkDescriptorBufferInfo info{b.handle, 0, b.size};
        VkWriteDescriptorSet w{VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};
        w.dstSet = set; w.dstBinding = binding; w.descriptorCount = 1; w.descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER; w.pBufferInfo = &info;
        vkUpdateDescriptorSets(device, 1, &w, 0, nullptr);
    }
    // Own sets: destination (may be null), up to three sampled views, optional buffers.
    VkDescriptorSet ownSet(VkImageView dst, std::initializer_list<VkImageView> sampled, const Buffer* guideBuffer = nullptr, const Buffer* maskBuffer = nullptr) {
        const VkDescriptorSet set = allocate(ownSetLayout);
        if (dst) writeImage(set, 0, VK_DESCRIPTOR_TYPE_STORAGE_IMAGE, dst);
        uint32_t binding = 1;
        for (VkImageView view : sampled) writeImage(set, binding++, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, view);
        if (guideBuffer) writeBuffer(set, 4, *guideBuffer);
        if (maskBuffer) writeBuffer(set, 5, *maskBuffer);
        return set;
    }
    // Later passes read what earlier passes of the batch (and of earlier batches) wrote.
    void sync(VkCommandBuffer cmd) {
        VkMemoryBarrier barrier{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
        barrier.srcAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
        barrier.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
        vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1, &barrier, 0, nullptr, 0, nullptr);
    }
    void dispatchOwn(VkCommandBuffer cmd, VkPipeline pipeline, VkDescriptorSet set, const OwnParams& params, uint32_t columns, uint32_t rows) {
        vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
        vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, ownLayout, 0, 1, &set, 0, nullptr);
        vkCmdPushConstants(cmd, ownLayout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(params), &params);
        vkCmdDispatch(cmd, (columns + 7) / 8, (rows + 7) / 8, 1);
        sync(cmd);
    }
    OwnParams params() const {
        OwnParams p{};
        p.full[0] = int32_t(width); p.full[1] = int32_t(height); p.grid[0] = int32_t(gw); p.grid[1] = int32_t(gh);
        return p;
    }
    void recordAnalysis(VkCommandBuffer cmd, uint32_t current, bool motion) {
        sync(cmd); // after whatever earlier batches wrote
        // The pyramid of the new frame; the previous frame's is kept from its own batch.
        for (uint32_t level = first; level < Levels; ++level) {
            OwnParams p = params();
            p.dst[0] = int32_t(lumaSize[level][0]); p.dst[1] = int32_t(lumaSize[level][1]);
            if (level > first) { p.src[0] = int32_t(lumaSize[level - 1][0]); p.src[1] = int32_t(lumaSize[level - 1][1]); }
            p.mode = level == first ? 0 : 1; p.radius = lumaTaps;
            dispatchOwn(cmd, luma, lumaSets[level][current], p, lumaSize[level][0], lumaSize[level][1]);
        }
        if (!motion) return; // history only, or no earlier frame: the pyramid is all that is kept
        for (uint32_t level = Levels; level-- > first;) {
            OwnParams p = params();
            p.dst[0] = int32_t(flowSize[level][0]); p.dst[1] = int32_t(flowSize[level][1]);
            p.src[0] = int32_t(lumaSize[level][0]); p.src[1] = int32_t(lumaSize[level][1]);
            p.mode = level == Levels - 1 ? 1 : level == 0 ? 2 : 0; p.radius = coarseRadius;
            dispatchOwn(cmd, flow, flowSets[level][current], p, flowSize[level][0], flowSize[level][1]);
        }
        OwnParams p = params();
        p.dst[0] = int32_t(gw); p.dst[1] = int32_t(gh);
        dispatchOwn(cmd, smooth, smoothSet, p, gw, gh);
        if (overlayMask) dispatchOwn(cmd, mask, maskSets[current], params(), (width + 31) / 32, height);
    }
};
Runtime::Runtime(VkPhysicalDevice physical, VkDevice device, const Model& model,
        uint32_t width, uint32_t height, std::array<Frame, 2> inputs, std::span<const Frame> outputs, const Options& options)
        : impl(std::make_unique<Impl>()) {
    if (width < 2 || height < 2 || width > 8192 || height > 8192 || uint64_t(width) * height > 8294400 ||
        !std::isfinite(options.flow) || options.flow < 0.25f || options.flow > 1.f || outputs.empty() || outputs.size() > 3)
        throw std::runtime_error("MAKO: invalid geometry, flow scale or output count");
    auto& r = *impl; r.physical = physical; r.device = device; r.width = width; r.height = height;
    r.outputCount = uint32_t(outputs.size()); r.overlayMask = options.overlayMask;
    r.inputs = inputs; std::copy(outputs.begin(), outputs.end(), r.outputs.begin());
    r.gw = std::max(2u, uint32_t(std::ceil(double(width) * options.flow / 8))); r.gh = std::max(2u, uint32_t(std::ceil(double(height) * options.flow / 8)));
    r.coarseRadius = options.performance ? 2 : 3;
    // Motion levels halve the grid; each level's luma image has two texels per motion cell.
    r.first = options.performance ? 1 : 0;
    r.flowSize[0] = r.flowSize[1] = {r.gw, r.gh};
    for (uint32_t level = 2; level < Levels; ++level)
        r.flowSize[level] = {std::max(1u, (r.flowSize[level - 1][0] + 1) / 2), std::max(1u, (r.flowSize[level - 1][1] + 1) / 2)};
    r.lumaSize[0] = {4 * r.gw, 4 * r.gh};
    for (uint32_t level = 1; level < Levels; ++level) r.lumaSize[level] = {2 * r.flowSize[level][0], 2 * r.flowSize[level][1]};
    const double footprint = std::max(double(width) / r.lumaSize[r.first][0], double(height) / r.lumaSize[r.first][1]);
    r.lumaTaps = std::clamp(int32_t(std::ceil(footprint / 2)), 1, 4);
    VkPhysicalDeviceProperties props; vkGetPhysicalDeviceProperties(physical, &props);
    const VkDeviceSize maskBytes = 4ull * ((width + 3) / 4 + 2 * ((width + 31) / 32)) * height;
    const VkDeviceSize guideBytes = 5ull * r.gw * r.gh * sizeof(float);
    if (std::max(maskBytes, guideBytes) > props.limits.maxStorageBufferRange || props.limits.maxPushConstantsSize < sizeof(OwnParams))
        throw std::runtime_error("MAKO: device storage or push-constant limit");
    r.weights = r.buffer(sizeof(model.weights), model.weights.data()); r.guide = r.buffer(guideBytes);
    // The released transport shader reads a per-pixel overlay byte map, two bit planes and two
    // counters. Bloodframe's detector fills the byte map and the first plane; the second plane and
    // the counters stay zero (no exemptions, the overlay map always applies).
    r.masks = r.buffer(maskBytes); r.stats = r.buffer(8);
    r.blendSetLayout = r.setLayout(blendTypes); r.ownSetLayout = r.setLayout(ownTypes);
    r.blendLayout = r.pipelineLayout(r.blendSetLayout, sizeof(BlendParams));
    r.ownLayout = r.pipelineLayout(r.ownSetLayout, sizeof(OwnParams));
    // Bloodframe's analysis passes in half precision when asked for and the driver takes them.
    if (options.half) {
        try {
            r.luma = r.pipeline(bloodframe_luma16_spirv, r.ownLayout); r.flow = r.pipeline(bloodframe_flow16_spirv, r.ownLayout);
            r.smooth = r.pipeline(bloodframe_smooth16_spirv, r.ownLayout); r.mask = r.pipeline(bloodframe_mask16_spirv, r.ownLayout);
            r.half = true;
        } catch (const std::exception&) {
            for (VkPipeline* pipeline : {&r.luma, &r.flow, &r.smooth, &r.mask})
                if (*pipeline) { vkDestroyPipeline(device, *pipeline, nullptr); *pipeline = VK_NULL_HANDLE; }
        }
    }
    if (!r.half) {
        r.luma = r.pipeline(bloodframe_luma_spirv, r.ownLayout); r.flow = r.pipeline(bloodframe_flow_spirv, r.ownLayout);
        r.smooth = r.pipeline(bloodframe_smooth_spirv, r.ownLayout); r.mask = r.pipeline(bloodframe_mask_spirv, r.ownLayout);
    }
    // The guidance pass and the released transport shader are 32-bit: its buffers are float arrays.
    r.guidePipeline = r.pipeline(bloodframe_guide_spirv, r.ownLayout); r.blend = r.pipeline(model.transport, r.blendLayout);
    VkSamplerCreateInfo sc{VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO}; sc.magFilter = VK_FILTER_LINEAR; sc.minFilter = VK_FILTER_LINEAR;
    sc.mipmapMode = VK_SAMPLER_MIPMAP_MODE_NEAREST; sc.addressModeU = sc.addressModeV = sc.addressModeW = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE;
    check(vkCreateSampler(device, &sc, nullptr, &r.sampler), "MAKO sampler");
    for (uint32_t level = r.first; level < Levels; ++level) {
        for (auto& image : r.lumaImages[level]) image = r.image(r.lumaSize[level][0], r.lumaSize[level][1], VK_FORMAT_R8G8B8A8_UNORM);
        r.flowImages[level] = r.image(r.flowSize[level][0], r.flowSize[level][1], VK_FORMAT_R16G16B16A16_SFLOAT);
    }
    r.smoothImage = r.image(r.gw, r.gh, VK_FORMAT_R16G16B16A16_SFLOAT);

    // Every descriptor set is fixed for the life of the runtime: nothing is rewritten per batch.
    const uint32_t ownSets = 4 * Levels + 4, blendSets = 4 * r.outputCount;
    VkDescriptorPoolSize sizes[] = {{VK_DESCRIPTOR_TYPE_STORAGE_IMAGE, ownSets + blendSets + 1},
        {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 2 * ownSets + 4 * blendSets + 1},
        {VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 3 * ownSets + 2 * blendSets + 1}};
    VkDescriptorPoolCreateInfo dp{VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO}; dp.maxSets = ownSets + blendSets + 1; dp.poolSizeCount = 3; dp.pPoolSizes = sizes;
    check(vkCreateDescriptorPool(device, &dp, nullptr, &r.descriptors), "MAKO descriptor pool");
    for (uint32_t current = 0; current < 2; ++current) {
        const uint32_t previous = 1 - current;
        for (uint32_t level = r.first; level < Levels; ++level) {
            r.lumaSets[level][current] = r.ownSet(r.lumaImages[level][current]->view,
                {level == r.first ? inputs[current].view : r.lumaImages[level - 1][current]->view});
            // The coarsest level has no prediction; its third image is bound but never sampled.
            const VkImageView coarser = r.flowImages[level + 1 < Levels ? level + 1 : r.first]->view;
            r.flowSets[level][current] = r.ownSet(r.flowImages[level]->view,
                {r.lumaImages[level][previous]->view, r.lumaImages[level][current]->view, coarser});
        }
        r.maskSets[current] = r.ownSet(VK_NULL_HANDLE, {inputs[previous].view, inputs[current].view, r.smoothImage->view}, nullptr, r.masks.get());
        for (uint32_t previousInput = 0; previousInput < 2; ++previousInput)
            for (uint32_t output = 0; output < r.outputCount; ++output) {
                const VkDescriptorSet set = r.allocate(r.blendSetLayout);
                r.writeImage(set, 0, VK_DESCRIPTOR_TYPE_STORAGE_IMAGE, outputs[output].view);
                r.writeBuffer(set, 1, *r.guide);
                r.writeImage(set, 2, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, inputs[previousInput].view);
                r.writeImage(set, 3, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, inputs[current].view);
                r.writeBuffer(set, 4, *r.weights); r.writeBuffer(set, 5, *r.masks); r.writeBuffer(set, 6, *r.stats);
                r.blendSets[previousInput][current][output] = set;
            }
    }
    r.smoothSet = r.ownSet(r.smoothImage->view, {r.flowImages[r.first]->view});
    r.guideSet = r.ownSet(VK_NULL_HANDLE, {r.smoothImage->view}, r.guide.get());

    // Layout transitions are recorded by the caller's first primary; no queue or fence belongs here.
}
Runtime::~Runtime() = default;
bool Runtime::halfPrecision() const { return impl->half; }
void Runtime::rebind(std::array<Frame, 2> inputs) {
    auto& r = *impl;
    if (r.abandoned) throw std::runtime_error("MAKO: abandoned recording requires context retirement");
    if (!inputs[0].image || !inputs[0].view || !inputs[1].image || !inputs[1].view ||
        inputs[0].image == inputs[1].image)
        throw std::runtime_error("MAKO requires two distinct source snapshots");
    for (uint32_t i = 0; i < r.outputCount; ++i)
        if (inputs[0].image == r.outputs[i].image || inputs[1].image == r.outputs[i].image)
            throw std::runtime_error("MAKO source must not alias an output");
    // The caller must retire all command buffers and output readers before rebinding descriptors.
    r.inputs = inputs;
    r.analysisReady = false; r.phaseOutputs = 0; r.lastPhase = -1;
    for (uint32_t current = 0; current < 2; ++current) {
        const uint32_t previous = 1 - current;
        r.writeImage(r.lumaSets[r.first][current], 1, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, inputs[current].view);
        r.writeImage(r.maskSets[current], 1, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, inputs[previous].view);
        r.writeImage(r.maskSets[current], 2, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, inputs[current].view);
        for (uint32_t previousInput = 0; previousInput < 2; ++previousInput)
            for (uint32_t output = 0; output < r.outputCount; ++output) {
                const VkDescriptorSet set = r.blendSets[previousInput][current][output];
                r.writeImage(set, 2, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, inputs[previousInput].view);
                r.writeImage(set, 3, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, inputs[current].view);
            }
    }
}
void Runtime::recordPair(VkCommandBuffer cmd, std::span<const float> times, VkQueryPool queries) {
    auto& r = *impl;
    if (r.abandoned) throw std::runtime_error("MAKO: abandoned recording requires context retirement");
    if (!cmd || times.empty() || times.size() > r.outputCount)
        throw std::runtime_error("MAKO: invalid command buffer or output count");
    float last = -1;
    for (float time : times) {
        if (!std::isfinite(time) || time < 0 || time > 1 || time <= last)
            throw std::runtime_error("MAKO: phases must be finite, increasing and in [0,1]");
        last = time;
    }
    record(cmd, times, 0, true, queries);
    r.phaseOutputs = (1u << times.size()) - 1; r.lastPhase = times.back();
}
void Runtime::recordPhase(VkCommandBuffer cmd, uint32_t output, float phase, VkQueryPool queries) {
    auto& r = *impl;
    if (r.abandoned) throw std::runtime_error("MAKO: abandoned recording requires context retirement");
    if (!cmd || output >= r.outputCount || (r.phaseOutputs & (1u << output)))
        throw std::runtime_error("MAKO: invalid or already recorded phase output");
    if (!std::isfinite(phase) || phase < 0 || phase > 1 || phase <= r.lastPhase)
        throw std::runtime_error("MAKO: phases must be finite, increasing and in [0,1]");
    record(cmd, std::span(&phase, 1), output, !r.analysisReady, queries);
    r.phaseOutputs |= 1u << output; r.lastPhase = phase;
}
void Runtime::abandon() { impl->abandoned = true; }
void Runtime::record(VkCommandBuffer cmd, std::span<const float> times,
        uint32_t firstOutput, bool analysis, VkQueryPool queries) {
    auto& r = *impl;
    // All validation precedes recording. The host owns/resets these two timestamps and its
    // covering fence. Each child's timestamps include exactly its own GPU work.
    if (queries) vkCmdWriteTimestamp(cmd, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, queries, 0);
    auto transition = [&](VkImage image, VkImageLayout oldLayout, VkImageLayout newLayout,
                          VkAccessFlags src, VkAccessFlags dst, VkPipelineStageFlags srcStage,
                          VkPipelineStageFlags dstStage) {
        VkImageMemoryBarrier b{VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER};
        b.srcAccessMask = src; b.dstAccessMask = dst; b.oldLayout = oldLayout; b.newLayout = newLayout;
        b.srcQueueFamilyIndex = b.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
        b.image = image; b.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
        vkCmdPipelineBarrier(cmd, srcStage, dstStage, 0, 0, nullptr, 0, nullptr, 1, &b);
    };
    if (!r.initialized) {
        auto prepare = [&](const Image& image) {
            transition(image.handle, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_GENERAL, 0,
                VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT,
                VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT);
        };
        for (uint32_t level = r.first; level < Levels; ++level) {
            prepare(*r.lumaImages[level][0]); prepare(*r.lumaImages[level][1]); prepare(*r.flowImages[level]);
        }
        prepare(*r.smoothImage);
    }
    for (const Frame& input : r.inputs)
        transition(input.image, VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL, VK_IMAGE_LAYOUT_GENERAL,
            VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_TRANSFER_WRITE_BIT, VK_ACCESS_SHADER_READ_BIT,
            VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT);
    for (uint32_t output = 0; output < r.outputCount; ++output)
        transition(r.outputs[output].image, r.initialized ? VK_IMAGE_LAYOUT_GENERAL : VK_IMAGE_LAYOUT_UNDEFINED,
            VK_IMAGE_LAYOUT_GENERAL, r.initialized ? VK_ACCESS_MEMORY_READ_BIT | VK_ACCESS_MEMORY_WRITE_BIT : 0,
            VK_ACCESS_SHADER_WRITE_BIT, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT);
    // A pair lease pins these resources across separately submitted siblings.
    // Queue-order barriers protect the guide from the preceding phase's reads.
    r.sync(cmd);
    if (analysis) {
        r.recordAnalysis(cmd, 0, false);
        r.recordAnalysis(cmd, 1, true);
    }
    for (size_t i = 0; i < times.size(); ++i) {
        OwnParams own = r.params(); own.mode = 0; own.time = times[i];
        r.dispatchOwn(cmd, r.guidePipeline, r.guideSet, own, r.gw, r.gh);
        const BlendParams params{int32_t(r.width), int32_t(r.height), int32_t(r.gw * r.gh), 2,
            int32_t(r.gw), int32_t(r.gh), int32_t(r.width), int32_t(r.height), times[i]};
        vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, r.blend);
        vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, r.blendLayout, 0, 1,
            &r.blendSets[0][1][firstOutput + i], 0, nullptr);
        vkCmdPushConstants(cmd, r.blendLayout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(params), &params);
        vkCmdDispatch(cmd, (r.width + 7) / 8, (r.height + 7) / 8, 1);
        // The next phase overwrites guidance only after this phase has consumed it.
        r.sync(cmd);
    }
    for (const Frame& input : r.inputs)
        transition(input.image, VK_IMAGE_LAYOUT_GENERAL, VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL,
            VK_ACCESS_SHADER_READ_BIT, VK_ACCESS_SHADER_READ_BIT,
            VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT);
    for (size_t i = 0; i < times.size(); ++i)
        transition(r.outputs[firstOutput + i].image, VK_IMAGE_LAYOUT_GENERAL, VK_IMAGE_LAYOUT_GENERAL,
            VK_ACCESS_SHADER_WRITE_BIT, VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_TRANSFER_READ_BIT,
            VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT);
    if (queries) vkCmdWriteTimestamp(cmd, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, queries, 1);
    r.initialized = true;
    r.analysisReady = true;
}
} // namespace Bloodframe::Mako
