/* MIT. Structural shader-interface tests; fixtures contain no proprietary
 * shaders and do not claim optical-flow or driver correctness. */
#include "spirv.hpp"
#include "shaders.hpp"
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <vector>

namespace {
constexpr uint32_t features=LSFG_SHADER_FLOAT16|LSFG_SHADER_STORAGE_EXTENDED_FORMATS|
    LSFG_SHADER_STORAGE_WRITE_WITHOUT_FORMAT;
using Words=std::vector<uint32_t>;
Words module(bool half=false) {
    Words words{0x07230203u,0x00010000u,0,100,0,
        (2u<<16)|17,1,(2u<<16)|17,49,(2u<<16)|17,50,(2u<<16)|17,56};
    if (half) words.insert(words.end(),{(2u<<16)|17,9});
    words.insert(words.end(),{(3u<<16)|14,0,1,(5u<<16)|15,5,1,0x6e69616du,0});
    // Deliberately unsorted: class-numbered UBO=0, sampler=16, sampled=32,
    // storage=48 must become 0,1,2,3 without depending on instruction order.
    for (const uint32_t binding:{48u,0u,32u,16u}) {
        const uint32_t id=binding+2;
        words.insert(words.end(),{(4u<<16)|71,id,34,0,(4u<<16)|71,id,33,binding});
    }
    return words;
}
std::vector<uint8_t> bytes(const Words& words) {
    std::vector<uint8_t> out(words.size()*4); std::memcpy(out.data(),words.data(),out.size()); return out;
}
unsigned assertions=0;
void expect(bool value,const char *name) {
    ++assertions;
    if (!value) throw std::runtime_error(name);
}
void rejected(std::vector<uint8_t> input,bool half,uint32_t enabled,const char *name,
        std::array<unsigned,4> layout={1,1,1,1}) {
    const auto original=input;
    expect(!lsfg_prepare_spirv(input,half,enabled,layout).empty(),name);
    expect(input==original,"rejection modified shader bytes");
}
}
int main() {
    try {
        for (bool half:{false,true}) {
            auto data=bytes(module(half));
            expect(lsfg_prepare_spirv(data,half,features,{1,1,1,1}).empty(),"supported native set rejected");
            Words words(data.size()/4); std::memcpy(words.data(),data.data(),data.size());
            for (size_t at=5;at<words.size();at+=words[at]>>16)
                if ((words[at]&65535)==71 && words[at+2]==33)
                    expect(words[at+3]==(words[at+1]-2)/16,"binding rank mismatch");
        }
        rejected(bytes(module(true)),true,features&~LSFG_SHADER_FLOAT16,"disabled Float16 accepted");
        rejected(bytes(module(true)),false,features,"Float16 capability in FP32 set accepted");
        rejected(bytes(module()),false,features&~LSFG_SHADER_STORAGE_EXTENDED_FORMATS,"disabled extended storage accepted");
        rejected(bytes(module()),false,features&~LSFG_SHADER_STORAGE_WRITE_WITHOUT_FORMAT,"disabled write without format accepted");
        rejected(bytes(module()),false,features,"wrong descriptor class counts accepted",{1,2,1,1});
        auto words=module(); words.push_back((2u<<16)|17); words.push_back(22);
        rejected(bytes(words),false,features,"Int16 accepted");
        words=module(); words.insert(words.end(),{(2u<<16)|10,0});
        rejected(bytes(words),false,features,"extension accepted");
        words=module(); words.back()=0;
        rejected(bytes(words),false,features,"duplicate binding accepted");
        words=module(); words[words.size()-5]=1;
        rejected(bytes(words),false,features,"nonzero descriptor set accepted");
        words=module(); words[5]=0;
        rejected(bytes(words),false,features,"zero-length instruction accepted");
        words=module(); words.back()=64;
        rejected(bytes(words),false,features,"unknown descriptor class accepted");
        words=module(); words[words.size()-4]=(7u<<16)|71;
        rejected(bytes(words),false,features,"truncated instruction accepted");
        words=module(); words[3]=0;
        rejected(bytes(words),false,features,"zero ID bound accepted");
        words=module(); words[4]=1;
        rejected(bytes(words),false,features,"unknown schema accepted");
        words=module(); words[1]=0x00010700u;
        rejected(bytes(words),false,features,"future SPIR-V accepted");
        words=module(); words[0]=0;
        rejected(bytes(words),false,features,"invalid magic accepted");
        auto data=bytes(module()); data.push_back(0);
        rejected(data,false,features,"unaligned module accepted");
        rejected({},false,features,"empty module accepted");
        std::printf("PASS LSFG native shader interface: %u assertions\n",assertions);
        return 0;
    } catch (const std::exception& e) {
        std::fprintf(stderr,"FAIL: %s\n",e.what()); return 1;
    }
}
