/* MIT. Resource names/IDs from lsfg-vk d76e12e (MIT). SPIR-V set offsets
 * follow Bloodframe f4ac713 (MIT, copyright 2026 ducvd89). No proprietary bytecode. */
#include "shaders.hpp"
#include "spirv.hpp"
#include "extract/trans.hpp"
#include <pe-parse/parse.h>
#include <array>
#include <fstream>
#include <map>
#include <memory>
#include <stdexcept>
namespace {
struct Source {
    std::array<std::array<std::vector<uint8_t>,48>,3> resources;
    std::array<std::vector<uint8_t>,48> translated;
    bool performance{};
    std::array<bool,3> invalid{};
};
int resource(void* data,const peparse::resource& r) {
    if (r.type!=peparse::RT_RCDATA || r.name<255 || r.name>400) return 0;
    auto& source=*static_cast<Source*>(data);
    // Index zero is DXBC; indices one/two are the dll's own FP16/FP32
    // SPIR-V. Resource 303 and 352 are gaps, not shaders in these sets.
    const unsigned group=(r.name-255)/49,base=255+49*group,index=r.name-base;
    if (index>=48 || (index>=2 && (index>=25)!=source.performance)) return 0;
    auto& bytes=source.resources[group][index];
    if (!r.buf || r.buf->bufLen<4 || r.buf->bufLen>(16u<<20) || !bytes.empty()) {
        source.invalid[group]=true; return 0;
    }
    bytes.assign(r.buf->buf,r.buf->buf+r.buf->bufLen);
    return 0;
}
const std::map<std::string,unsigned> ids={
    {"mipmaps",255},{"generate",256},
    {"alpha[0]",267},{"alpha[1]",268},{"alpha[2]",269},{"alpha[3]",270},
    {"beta[0]",275},{"beta[1]",276},{"beta[2]",277},{"beta[3]",278},{"beta[4]",279},
    {"gamma[0]",257},{"gamma[1]",259},{"gamma[2]",260},{"gamma[3]",261},{"gamma[4]",262},
    {"delta[0]",257},{"delta[1]",263},{"delta[2]",264},{"delta[3]",265},{"delta[4]",266},
    {"delta[5]",258},{"delta[6]",271},{"delta[7]",272},{"delta[8]",273},{"delta[9]",274}
};
// Exact descriptor classes from the backend's shader constructors, before
// their consecutive binding numbering. Reject an unknown dll interface instead
// of dispatching it with a nearly matching descriptor layout.
std::array<unsigned,4> bindings(const std::string& name,bool performance) {
    const unsigned channels=performance ? 2u : 4u;
    if (name=="mipmaps") return {1,1,1,7};
    if (name=="generate") return {1,2,5,1};
    if (name=="alpha[0]") return {0,1,1,channels/2};
    if (name=="alpha[1]") return {0,1,channels/2,channels/2};
    if (name=="alpha[2]") return {0,1,channels/2,channels};
    if (name=="alpha[3]") return {0,1,channels,channels};
    if (name=="beta[0]") return {0,1,channels*3,2};
    if (name=="beta[4]") return {1,1,2,6};
    if (name.starts_with("beta")) return {0,1,2,2};
    if (name=="gamma[0]" || name=="delta[0]") return {1,2,channels*2+1,3};
    if (name=="gamma[1]" || name=="delta[1]") return {0,1,3,channels};
    if (name=="gamma[2]" || name=="gamma[3]" || name=="delta[2]" || name=="delta[3]")
        return {0,1,channels,channels};
    if (name=="gamma[4]" || name=="delta[4]") return {1,2,channels+2,1};
    if (name=="delta[5]") return {1,2,channels*2+2,channels/2};
    if (name=="delta[9]") return {1,2,channels/2+1,1};
    if (name.starts_with("delta")) return {0,1,channels/2,channels/2};
    throw std::runtime_error("unknown LSFG shader name");
}
std::shared_ptr<Source> read(const char *path,bool performance) {
    if (!path || !*path) throw std::runtime_error("user's Lossless.dll path is empty");
    std::ifstream file(path,std::ios::binary|std::ios::ate);
    const auto size=file.tellg();
    if (!file || size<64 || size>(64u<<20))
        throw std::runtime_error("user's Lossless.dll must be a readable PE file no larger than 64 MiB");
    file.close();
    auto source=std::make_shared<Source>(); source->performance=performance;
    auto* pe=peparse::ParsePEFromFile(path);
    if (!pe) throw std::runtime_error("cannot parse user's Lossless.dll");
    peparse::IterRsrc(pe,resource,source.get()); peparse::DestructParsedPE(pe);
    return source;
}
}
const char *lsfg_shader_set_name(LsfgShaderSet set) {
    switch (set) {
    case LsfgShaderSet::HalfSpirv: return "FP16 SPIR-V";
    case LsfgShaderSet::FullSpirv: return "FP32 SPIR-V";
    default: return "FP32 DXBC translated";
    }
}
LsfgShaders lsfg_user_shader_set(const char *path,bool performance,uint32_t features,
        bool prefer_half,LsfgShaderSet first) {
    auto source=read(path,performance);
    std::string reason;
    for (const auto set:{LsfgShaderSet::HalfSpirv,LsfgShaderSet::FullSpirv}) {
        if (set<first) continue;
        std::string why;
        const bool half=set==LsfgShaderSet::HalfSpirv;
        const unsigned group=half ? 1u : 2u;
        auto modules=std::make_shared<std::map<std::string,std::vector<uint8_t>>>();
        if (half && !prefer_half) why="FP16 disabled in settings";
        else if (half && !(features&LSFG_SHADER_FLOAT16)) why="shaderFloat16 not enabled";
        else if (source->invalid[group]) why="ambiguous or oversized SPIR-V resources";
        else for (const auto& [name,id]:ids) {
            const unsigned index=id-255+(performance && id>=257 ? 23 : 0);
            auto bytes=source->resources[group][index];
            why=lsfg_prepare_spirv(bytes,half,features,bindings(name,performance));
            if (!why.empty()) { why=name+": "+why; break; }
            modules->emplace(name,std::move(bytes));
        }
        if (why.empty()) return {
            [modules](const std::string& name) { return modules->at(name); },set,
            reason.empty() ? "native shader resources from the user's Lossless.dll" : reason};
        if (!reason.empty()) reason+="; ";
        reason+=std::string(lsfg_shader_set_name(set))+": "+why;
    }
    if (source->invalid[0]) throw std::runtime_error("ambiguous or invalid Lossless.dll DXBC resources");
    for (const auto& [name,id]:ids) {
        const auto& bytes=source->resources[0][id-255+(performance && id>=257 ? 23 : 0)];
        if (bytes.size()<4 || bytes[0]!='D' || bytes[1]!='X' || bytes[2]!='B' || bytes[3]!='C')
            throw std::runtime_error("Lossless.dll lacks selected LSFG 3.1 shader resources");
    }
    return {[source](const std::string& name) {
        const auto id=ids.at(name);
        const auto at=id-255+(source->performance && id>=257 ? 23 : 0);
        if (source->translated[at].empty())
            source->translated[at]=Extract::translateShader(std::move(source->resources[0][at]));
        return source->translated[at];
    },LsfgShaderSet::Dxbc,reason.empty() ? "legacy DXBC compatibility path" : reason};
}
std::function<std::vector<uint8_t>(const std::string&)> lsfg_user_shaders(const char *path,bool performance) {
    return lsfg_user_shader_set(path,performance,0,false,LsfgShaderSet::Dxbc).load;
}
