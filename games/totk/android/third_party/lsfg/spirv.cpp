/* MIT. See spirv.hpp for source attribution. */
#include "spirv.hpp"
#include "shaders.hpp"
#include <algorithm>
#include <cstring>
#include <map>
#include <set>
#include <utility>

std::string lsfg_prepare_spirv(std::vector<uint8_t>& bytes, bool half,
        uint32_t features, const std::array<unsigned,4>& expected) {
    if (bytes.size()<20 || bytes.size()%4 || bytes.size()>(16u<<20))
        return "missing or invalid SPIR-V resource size";
    std::vector<uint32_t> words(bytes.size()/4);
    std::memcpy(words.data(),bytes.data(),bytes.size());
    if (words[0]!=0x07230203u || words[1]<0x00010000u ||
        words[1]>0x00010600u || !words[3] || words[4])
        return "unsupported SPIR-V header";
    std::vector<std::pair<uint32_t,size_t>> bindings;
    std::map<uint32_t,uint32_t> sets;
    std::set<uint32_t> binding_ids;
    std::array<unsigned,4> counts{};
    bool shader=false,compute=false,memory_model=false;
    for (size_t at=5;at<words.size();) {
        const uint32_t count=words[at]>>16,op=words[at]&0xffffu;
        if (!count || count>words.size()-at) return "malformed SPIR-V instruction";
        if (op==10) return "unsupported SPIR-V extension"; // OpExtension
        if (op==17) { // OpCapability
            if (count!=2) return "malformed SPIR-V capability";
            switch (words[at+1]) {
            case 1: shader=true; break;
            case 9:
                if (!half || !(features&LSFG_SHADER_FLOAT16))
                    return "shaderFloat16 is not enabled on the game VkDevice";
                break;
            case 49:
                if (!(features&LSFG_SHADER_STORAGE_EXTENDED_FORMATS))
                    return "shaderStorageImageExtendedFormats is not enabled";
                break;
            case 50: break; // ImageQuery: core Shader capability
            case 56:
                if (!(features&LSFG_SHADER_STORAGE_WRITE_WITHOUT_FORMAT))
                    return "shaderStorageImageWriteWithoutFormat is not enabled";
                break;
            default: return "unsupported SPIR-V capability "+std::to_string(words[at+1]);
            }
        } else if (op==14) { // OpMemoryModel: Logical, GLSL450
            if (count!=3 || words[at+1]!=0 || words[at+2]!=1 || memory_model)
                return "unsupported SPIR-V memory model";
            memory_model=true;
        } else if (op==15) { // OpEntryPoint: GLCompute, main
            if (count<5 || words[at+1]!=5 || words[at+3]!=0x6e69616du || words[at+4]!=0)
                return "unsupported SPIR-V entry point";
            compute=true;
        } else if (op==71) { // OpDecorate
            if (count<3) return "malformed SPIR-V decoration";
            const auto decoration=words[at+2];
            if (decoration==33 || decoration==34) {
                if (count!=4 || !words[at+1] || words[at+1]>=words[3])
                    return "malformed SPIR-V descriptor decoration";
                if (decoration==34) {
                    if (words[at+3] || !sets.emplace(words[at+1],0).second)
                        return "unsupported or duplicate descriptor set";
                } else {
                    const uint32_t value=words[at+3];
                    if (value>=64 || !binding_ids.insert(words[at+1]).second)
                        return "unsupported or duplicate descriptor binding";
                    ++counts[value/16];
                    bindings.emplace_back(value,at+3);
                }
            }
        }
        at+=count;
    }
    if (!shader || !compute || !memory_model) return "incomplete compute SPIR-V module";
    if (binding_ids.size()!=sets.size()) return "descriptor set/binding mismatch";
    for (const auto id:binding_ids)
        if (!sets.count(id)) return "descriptor binding lacks set zero";
    if (counts!=expected) return "descriptor resource counts do not match LSFG 3.1";
    std::sort(bindings.begin(),bindings.end());
    for (size_t i=0;i<bindings.size();++i) {
        if (i && bindings[i-1].first==bindings[i].first) return "duplicate descriptor binding number";
        words[bindings[i].second]=static_cast<uint32_t>(i);
    }
    std::memcpy(bytes.data(),words.data(),bytes.size());
    return {};
}
