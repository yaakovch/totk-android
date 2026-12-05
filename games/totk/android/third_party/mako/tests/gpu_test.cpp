// Portable GPU verification of released blend execution and independent guidance.
#include "runtime.hpp"
#include "api.h"
#include "pair_lease.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <functional>
#include <limits>
#include <iostream>
#include <numeric>

using namespace Bloodframe::Mako;
void require(bool value,const char* message){if(!value)throw std::runtime_error(message);}
static PFN_vkCmdDispatch observedDispatch;
static unsigned observedDispatches;
static VKAPI_ATTR void VKAPI_CALL countDispatch(VkCommandBuffer cmd,uint32_t x,uint32_t y,uint32_t z) {
    ++observedDispatches; observedDispatch(cmd,x,y,z);
}
struct DispatchCount {
    PFN_vkCmdDispatch saved;
    DispatchCount():saved(vkCmdDispatch) {
        require(!observedDispatch,"nested dispatch observer");
        observedDispatch=saved; observedDispatches=0; vkCmdDispatch=countDispatch;
    }
    ~DispatchCount(){vkCmdDispatch=saved;observedDispatch=nullptr;}
    unsigned count()const{return observedDispatches;}
};
struct Gpu {
    VkInstance instance{};VkPhysicalDevice physical{};VkDevice device{};VkQueue queue{};uint32_t family{};bool halfEnabled=false;
    Gpu() {
        check(volkInitialize(),"load Vulkan");
        VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};app.apiVersion=VK_API_VERSION_1_2;
        VkInstanceCreateInfo ci{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};ci.pApplicationInfo=&app;
        check(vkCreateInstance(&ci,nullptr,&instance),"test instance");volkLoadInstance(instance);
        uint32_t n=0;check(vkEnumeratePhysicalDevices(instance,&n,nullptr),"enumerate devices");require(n>0,"no Vulkan GPU");
        std::vector<VkPhysicalDevice> devices(n);check(vkEnumeratePhysicalDevices(instance,&n,devices.data()),"enumerate devices");
        physical=devices[0];uint32_t count=0;vkGetPhysicalDeviceQueueFamilyProperties(physical,&count,nullptr);
        std::vector<VkQueueFamilyProperties> queues(count);vkGetPhysicalDeviceQueueFamilyProperties(physical,&count,queues.data());
        family=UINT32_MAX;for(uint32_t i=0;i<count;++i)if(queues[i].queueFlags&VK_QUEUE_COMPUTE_BIT){family=i;break;}
        require(family!=UINT32_MAX,"no compute queue");
        float priority=1;VkDeviceQueueCreateInfo qc{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};qc.queueFamilyIndex=family;qc.queueCount=1;qc.pQueuePriorities=&priority;
        VkPhysicalDeviceProperties props;vkGetPhysicalDeviceProperties(physical,&props);
        VkPhysicalDeviceShaderFloat16Int8Features half{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SHADER_FLOAT16_INT8_FEATURES};
        VkPhysicalDeviceFeatures2 features{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2};features.pNext=&half;
        vkGetPhysicalDeviceFeatures2(physical,&features);
        halfEnabled=props.apiVersion>=VK_API_VERSION_1_2 && half.shaderFloat16;
        half.shaderFloat16=halfEnabled;half.shaderInt8=VK_FALSE;
        VkDeviceCreateInfo dc{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};dc.queueCreateInfoCount=1;dc.pQueueCreateInfos=&qc;
        if(halfEnabled)dc.pNext=&half;
        check(vkCreateDevice(physical,&dc,nullptr,&device),"test device");volkLoadDevice(device);vkGetDeviceQueue(device,family,0,&queue);
        std::cout<<"GPU: "<<props.deviceName<<"; shaderFloat16 enabled="<<halfEnabled<<'\n';
    }
    ~Gpu(){if(device){vkDeviceWaitIdle(device);vkDestroyDevice(device,nullptr);}if(instance)vkDestroyInstance(instance,nullptr);}
    uint32_t memoryType(uint32_t bits,VkMemoryPropertyFlags flags) {
        VkPhysicalDeviceMemoryProperties props;vkGetPhysicalDeviceMemoryProperties(physical,&props);
        for(uint32_t i=0;i<props.memoryTypeCount;++i)if((bits&(1u<<i)) && (props.memoryTypes[i].propertyFlags&flags)==flags)return i;
        throw std::runtime_error("no test memory type");
    }
};
// The test host, like the game renderer, owns every command, submission and fence.
struct Recorder {
    Gpu& gpu; VkCommandPool pool{}; VkCommandBuffer command{}; VkFence fence{}; VkQueryPool queries{};
    bool pending=false;
    Recorder(Gpu& g):gpu(g) {
        VkCommandPoolCreateInfo pc{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
        pc.queueFamilyIndex=g.family; pc.flags=VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
        check(vkCreateCommandPool(g.device,&pc,nullptr,&pool),"host command pool");
        VkCommandBufferAllocateInfo ai{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
        ai.commandPool=pool; ai.level=VK_COMMAND_BUFFER_LEVEL_PRIMARY; ai.commandBufferCount=1;
        check(vkAllocateCommandBuffers(g.device,&ai,&command),"host command buffer");
        VkFenceCreateInfo fc{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};check(vkCreateFence(g.device,&fc,nullptr,&fence),"host fence");
        VkQueryPoolCreateInfo qc{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO};qc.queryType=VK_QUERY_TYPE_TIMESTAMP;qc.queryCount=2;
        check(vkCreateQueryPool(g.device,&qc,nullptr,&queries),"host query pool");
    }
    ~Recorder(){if(pending)vkWaitForFences(gpu.device,1,&fence,VK_TRUE,5000000000ull);vkDestroyQueryPool(gpu.device,queries,nullptr);vkDestroyFence(gpu.device,fence,nullptr);vkDestroyCommandPool(gpu.device,pool,nullptr);}
    void begin() {
        check(vkResetCommandBuffer(command,0),"host reset");
        VkCommandBufferBeginInfo begin{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};begin.flags=VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
        check(vkBeginCommandBuffer(command,&begin),"host begin");
        vkCmdResetQueryPool(command,queries,0,2);
    }
    void submit() {
        check(vkEndCommandBuffer(command),"host end");check(vkResetFences(gpu.device,1,&fence),"host reset fence");
        VkSubmitInfo submit{VK_STRUCTURE_TYPE_SUBMIT_INFO};submit.commandBufferCount=1;submit.pCommandBuffers=&command;
        check(vkQueueSubmit(gpu.queue,1,&submit,fence),"host submit");
        pending=true;
    }
    void wait() {
        check(vkWaitForFences(gpu.device,1,&fence,VK_TRUE,5000000000ull),"host completion");
        pending=false;
    }
    void execute(const std::function<void(VkCommandBuffer)>& record) {
        begin();record(command);submit();wait();
    }
};
struct ReaderGate {
    Gpu& gpu; VkEvent event{};
    ReaderGate(Gpu& g):gpu(g) {
        VkEventCreateInfo ci{VK_STRUCTURE_TYPE_EVENT_CREATE_INFO};
        check(vkCreateEvent(gpu.device,&ci,nullptr,&event),"reader gate event");
    }
    ~ReaderGate(){vkSetEvent(gpu.device,event);vkDeviceWaitIdle(gpu.device);vkDestroyEvent(gpu.device,event,nullptr);}
    void hold(VkCommandBuffer cmd) {
        vkCmdWaitEvents(cmd,1,&event,VK_PIPELINE_STAGE_HOST_BIT,VK_PIPELINE_STAGE_TRANSFER_BIT,0,nullptr,0,nullptr,0,nullptr);
    }
    void release(){check(vkSetEvent(gpu.device,event),"release final reader");}
};
struct TestImage {
    Gpu& gpu;VkImage image{};VkDeviceMemory memory{};VkImageView view{};bool initialized=false;
    TestImage(Gpu& gpu,uint32_t w,uint32_t h):gpu(gpu) {
        VkImageCreateInfo ci{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};ci.imageType=VK_IMAGE_TYPE_2D;ci.format=VK_FORMAT_R8G8B8A8_UNORM;
        ci.extent={w,h,1};ci.mipLevels=1;ci.arrayLayers=1;ci.samples=VK_SAMPLE_COUNT_1_BIT;ci.tiling=VK_IMAGE_TILING_OPTIMAL;
        ci.usage=VK_IMAGE_USAGE_STORAGE_BIT|VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
        check(vkCreateImage(gpu.device,&ci,nullptr,&image),"test image");VkMemoryRequirements req;vkGetImageMemoryRequirements(gpu.device,image,&req);
        VkMemoryAllocateInfo ai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};ai.allocationSize=req.size;ai.memoryTypeIndex=gpu.memoryType(req.memoryTypeBits,VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
        check(vkAllocateMemory(gpu.device,&ai,nullptr,&memory),"test image memory");check(vkBindImageMemory(gpu.device,image,memory,0),"test image bind");
        VkImageViewCreateInfo vi{VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO};vi.image=image;vi.viewType=VK_IMAGE_VIEW_TYPE_2D;vi.format=ci.format;
        vi.subresourceRange={VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1};check(vkCreateImageView(gpu.device,&vi,nullptr,&view),"test image view");
    }
    ~TestImage(){vkDestroyImageView(gpu.device,view,nullptr);vkDestroyImage(gpu.device,image,nullptr);vkFreeMemory(gpu.device,memory,nullptr);}
    Frame frame()const{return {image,view};}
    void transition(VkCommandBuffer cmd,VkImageLayout from,VkImageLayout to,VkAccessFlags src,VkAccessFlags dst) {
        VkImageMemoryBarrier b{VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER};b.image=image;b.oldLayout=from;b.newLayout=to;
        b.srcAccessMask=src;b.dstAccessMask=dst;b.srcQueueFamilyIndex=b.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED;
        b.subresourceRange={VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1};
        vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,0,0,nullptr,0,nullptr,1,&b);
    }
};
struct Staging {
    Gpu& gpu;VkBuffer buffer{};VkDeviceMemory memory{};uint8_t* data{};
    Staging(Gpu& gpu,size_t size):gpu(gpu) {
        VkBufferCreateInfo ci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};ci.size=size;ci.usage=VK_BUFFER_USAGE_TRANSFER_SRC_BIT|VK_BUFFER_USAGE_TRANSFER_DST_BIT;
        check(vkCreateBuffer(gpu.device,&ci,nullptr,&buffer),"test staging");VkMemoryRequirements req;vkGetBufferMemoryRequirements(gpu.device,buffer,&req);
        VkMemoryAllocateInfo ai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};ai.allocationSize=req.size;
        ai.memoryTypeIndex=gpu.memoryType(req.memoryTypeBits,VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
        check(vkAllocateMemory(gpu.device,&ai,nullptr,&memory),"test staging memory");check(vkBindBufferMemory(gpu.device,buffer,memory,0),"test staging bind");
        check(vkMapMemory(gpu.device,memory,0,size,0,reinterpret_cast<void**>(&data)),"test staging map");
    }
    ~Staging(){vkUnmapMemory(gpu.device,memory);vkDestroyBuffer(gpu.device,buffer,nullptr);vkFreeMemory(gpu.device,memory,nullptr);}
};
std::array<float,3> cpuBlend(const Model& model,std::array<float,3>a,std::array<float,3>b,float t) {
    std::array<float,22> features{};
    for(int c=0;c<3;++c){features[c]=a[c];features[c+3]=b[c];features[c+6]=a[c];features[c+9]=b[c];}
    features[16]=0.5f;features[17]=t;
    float diff=0;for(int c=0;c<3;++c)diff+=std::abs(a[c]-b[c])/3;
    features[18]=features[19]=diff;
    std::array<float,8> hidden{};
    for(int i=0;i<8;++i){float v=model.weights[176+i];for(int j=0;j<22;++j)v+=model.weights[i*22+j]*features[j];hidden[i]=std::max(v,0.1f*v);}
    std::array<float,3> logits{std::log(std::max((1-t)*0.5f,1e-6f)),std::log(std::max(t*0.5f,1e-6f)),-6};
    for(int i=0;i<3;++i){logits[i]+=model.weights[208+i];for(int j=0;j<8;++j)logits[i]+=model.weights[184+i*8+j]*hidden[j];}
    const float max=*std::max_element(logits.begin(),logits.end());float total=0;
    for(auto& v:logits){v=std::exp(v-max);total+=v;}for(auto& v:logits)v/=total;
    std::array<float,3> result{};for(int c=0;c<3;++c)result[c]=t==0?a[c]:t==1?b[c]:a[c]*logits[0]+b[c]*logits[1]+((1-t)*a[c]+t*b[c])*logits[2];
    return result;
}
int main(int argc,char** argv) {
    try {
        require(argc==2,"expected verified model directory");auto model=readModel(argv[1]);Gpu gpu;
        constexpr uint32_t w=97,h=65;constexpr size_t bytes=w*h*4;
        TestImage a(gpu,w,h),b(gpu,w,h);std::array<std::unique_ptr<TestImage>,3> out;
        for(auto& image:out)image=std::make_unique<TestImage>(gpu,w,h);
        Staging staging(gpu,bytes*5);
        std::array<Frame,3> frames{out[0]->frame(),out[1]->frame(),out[2]->frame()};
        Options options;options.flow=1;options.performance=false;
        Runtime runtime(gpu.physical,gpu.device,model,w,h,{a.frame(),b.frame()},frames,options);
        Recorder recorder(gpu);
        auto pair=[&](Runtime& rt,std::span<const float> t,const std::function<void(VkCommandBuffer)>& pre,const std::function<void(VkCommandBuffer)>& post) {
            recorder.execute([&](VkCommandBuffer cmd){pre(cmd);rt.recordPair(cmd,t,recorder.queries);post(cmd);});
            uint64_t stamps[2]{};
            check(vkGetQueryPoolResults(gpu.device,recorder.queries,0,2,sizeof(stamps),stamps,sizeof(uint64_t),VK_QUERY_RESULT_64_BIT),"host actual timestamps");
            require(stamps[1]>stamps[0],"missing or reversed model GPU timestamps");
        };
        auto before=[&](VkCommandBuffer cmd) {
            for(int i=0;i<2;++i) {
                auto& image=i==0?a:b;
                image.transition(cmd,image.initialized?VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL:VK_IMAGE_LAYOUT_UNDEFINED,VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
                    image.initialized?VK_ACCESS_SHADER_READ_BIT:0,VK_ACCESS_TRANSFER_WRITE_BIT);
                VkBufferImageCopy region{};region.bufferOffset=i*bytes;region.imageSubresource={VK_IMAGE_ASPECT_COLOR_BIT,0,0,1};region.imageExtent={w,h,1};
                vkCmdCopyBufferToImage(cmd,staging.buffer,image.image,VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,1,&region);
                image.transition(cmd,VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL,VK_ACCESS_TRANSFER_WRITE_BIT,VK_ACCESS_SHADER_READ_BIT);image.initialized=true;
            }
        };
        auto readOutput=[&](VkCommandBuffer cmd,unsigned i) {
            out[i]->transition(cmd,VK_IMAGE_LAYOUT_GENERAL,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,VK_ACCESS_SHADER_WRITE_BIT,VK_ACCESS_TRANSFER_READ_BIT);
            VkBufferImageCopy region{};region.bufferOffset=(i+2)*bytes;region.imageSubresource={VK_IMAGE_ASPECT_COLOR_BIT,0,0,1};region.imageExtent={w,h,1};
            vkCmdCopyImageToBuffer(cmd,out[i]->image,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,staging.buffer,1,&region);
            out[i]->transition(cmd,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,VK_IMAGE_LAYOUT_GENERAL,VK_ACCESS_TRANSFER_READ_BIT,VK_ACCESS_SHADER_WRITE_BIT);
        };
        auto hostVisible=[&](VkCommandBuffer cmd) {
            VkMemoryBarrier barrier{VK_STRUCTURE_TYPE_MEMORY_BARRIER};barrier.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT;barrier.dstAccessMask=VK_ACCESS_HOST_READ_BIT;
            vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_HOST_BIT,0,1,&barrier,0,nullptr,0,nullptr);
        };
        auto after=[&](VkCommandBuffer cmd) {for(unsigned i=0;i<3;++i)readOutput(cmd,i);hostVisible(cmd);};
        std::array<float,3> times{0.25f,0.5f,0.75f};
        // Uniform, different endpoints force the released learned head to do observable work.
        for(size_t i=0;i<w*h;++i){uint8_t aa[]={230,20,50,255},bb[]={10,190,210,255};std::memcpy(staging.data+i*4,aa,4);std::memcpy(staging.data+bytes+i*4,bb,4);}
        pair(runtime,times,before,after);
        float maxError=0,learnedDifference=0;
        for(int pass=0;pass<3;++pass) {
            const auto expected=cpuBlend(model,{230/255.f,20/255.f,50/255.f},{10/255.f,190/255.f,210/255.f},times[pass]);
            for(int c=0;c<3;++c)learnedDifference=std::max(learnedDifference,std::abs(expected[c]-((1-times[pass])*staging.data[c]+times[pass]*staging.data[bytes+c])/255.f));
            for(size_t i=0;i<w*h;++i)for(int c=0;c<3;++c)
                maxError=std::max(maxError,std::abs(staging.data[(pass+2)*bytes+i*4+c]/255.f-expected[c]));
        }
        std::cout<<"Learned blend CPU/GPU maximum error: "<<maxError<<"; difference from crossfade: "<<learnedDifference<<'\n';
        if(maxError>1.1f/255)for(int pass=0;pass<3;++pass){
            const auto expected=cpuBlend(model,{230/255.f,20/255.f,50/255.f},{10/255.f,190/255.f,210/255.f},times[pass]);
            std::cout<<"phase "<<times[pass]<<" actual "<<int(staging.data[(pass+2)*bytes])<<','<<int(staging.data[(pass+2)*bytes+1])<<','<<int(staging.data[(pass+2)*bytes+2])<<" expected "<<expected[0]*255<<','<<expected[1]*255<<','<<expected[2]*255<<'\n';
        }
        require(maxError<=1.1f/255,"released GPU blend disagrees with independent CPU reference");
        require(learnedDifference>0.001f,"test must distinguish learned synthesis from linear crossfade");
        // Odd extents, arbitrary times including endpoints, unchanged detailed frames, repeated batches.
        for(size_t i=0;i<bytes;++i)staging.data[i]=staging.data[bytes+i]=uint8_t((i*37+i/13)%256);
        times={0,0.5f,1};
        for(int repeat=0;repeat<3;++repeat) {
            pair(runtime,times,before,after);
            for(int pass=0;pass<3;++pass)for(size_t i=0;i<bytes;++i)if(i%4!=3)
                require(std::abs(int(staging.data[(pass+2)*bytes+i])-int(staging.data[i]))<=1,"static/endpoint frame mismatch");
        }
        // A texture translating eight pixels: compare intermediate image with known ground truth.
        auto texture=[](int x,int y,int c){return uint8_t(std::clamp(128+int(55*std::sin(x*.13+c)+45*std::cos(y*.19+c)+20*std::sin(x*.21+y*.17)),0,255));};
        for(uint32_t y=0;y<h;++y)for(uint32_t x=0;x<w;++x)for(int c=0;c<4;++c) {
            staging.data[(y*w+x)*4+c]=c==3?255:texture(x,y,c);
            staging.data[bytes+(y*w+x)*4+c]=c==3?255:texture(int(x)-8,y,c);
        }
        times={0.25f,0.5f,0.75f};pair(runtime,times,before,after);
        double modelError=0,crossfadeError=0;
        for(uint32_t y=16;y<h-16;++y)for(uint32_t x=24;x<w-24;++x)for(int c=0;c<3;++c) {
            double truth=texture(int(x)-4,y,c);size_t i=(y*w+x)*4+c;
            modelError+=std::pow(staging.data[3*bytes+i]-truth,2);
            crossfadeError+=std::pow((staging.data[i]+staging.data[bytes+i])*0.5-truth,2);
        }
        std::cout<<"Translation squared error: generated="<<modelError<<" crossfade="<<crossfadeError<<'\n';
        require(modelError<crossfadeError,"motion-guided synthesis failed to improve on crossfade");
        bool rejected=false;try {std::array<float,3> invalid{0.5f,0.25f,1};runtime.recordPair(recorder.command,invalid,recorder.queries);}catch(...){rejected=true;}
        require(rejected,"invalid output timestamps accepted");
        // Inputs can be rebound only after the previous host fence. Swapping and restoring
        // them here verifies descriptors are refreshed, rather than stale temporal state.
        runtime.rebind({b.frame(),a.frame()});
        runtime.rebind({a.frame(),b.frame()});
        pair(runtime,times,before,after);
        for(float bad:{std::numeric_limits<float>::quiet_NaN(),-0.01f,1.01f}) {
            bool refused=false;try {runtime.recordPair(recorder.command,std::span(&bad,1),recorder.queries);}catch(...){refused=true;}
            require(refused,"invalid phase accepted");
        }
        options.flow=0.25f;options.performance=true;
        Runtime reduced(gpu.physical,gpu.device,model,w,h,{a.frame(),b.frame()},std::span(frames).first(1),options);
        pair(reduced,std::span(times).subspan(1,1),before,[&](VkCommandBuffer cmd) {
            out[0]->transition(cmd,VK_IMAGE_LAYOUT_GENERAL,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,VK_ACCESS_SHADER_WRITE_BIT,VK_ACCESS_TRANSFER_READ_BIT);
            VkBufferImageCopy region{};region.bufferOffset=2*bytes;region.imageSubresource={VK_IMAGE_ASPECT_COLOR_BIT,0,0,1};region.imageExtent={w,h,1};
            vkCmdCopyImageToBuffer(cmd,out[0]->image,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,staging.buffer,1,&region);
            out[0]->transition(cmd,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,VK_IMAGE_LAYOUT_GENERAL,VK_ACCESS_TRANSFER_READ_BIT,VK_ACCESS_SHADER_WRITE_BIT);
            VkMemoryBarrier visibility{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
            visibility.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT;visibility.dstAccessMask=VK_ACCESS_HOST_READ_BIT;
            vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_HOST_BIT,0,1,&visibility,0,nullptr,0,nullptr);
        });
        double reducedError=0;
        for(uint32_t y=16;y<h-16;++y)for(uint32_t x=24;x<w-24;++x)for(int c=0;c<3;++c) {
            size_t i=(y*w+x)*4+c;reducedError+=std::pow(staging.data[2*bytes+i]-double(texture(int(x)-4,y,c)),2);
        }
        std::cout<<"Translation squared error at flow 0.25: generated="<<reducedError<<'\n';
        require(reducedError<crossfadeError,"reduced-flow synthesis failed to improve on crossfade");
        // Exercise the actual C ABI used by the game, with real borrowed images and device.
        char error[256]{};int32_t context=0;
        require(totk_mako_initialize(vkGetInstanceProcAddr,gpu.instance,gpu.physical,gpu.device,
            argv[1],1,0.5f,0,error),error);
        auto borrowed=[](const TestImage& i){return totk_mako_image{i.image,i.view,VK_FORMAT_R8G8B8A8_UNORM};};
        std::array<totk_mako_image,3> abiOutputs{borrowed(*out[0]),borrowed(*out[1]),borrowed(*out[2])};
        auto badOutput=abiOutputs[0];badOutput.format=VK_FORMAT_R16G16B16A16_SFLOAT;
        require(!totk_mako_context(borrowed(a),borrowed(b),badOutput,w,h,&context,error),"C ABI accepted HDR output");
        require(!totk_mako_context(borrowed(a),borrowed(a),abiOutputs[0],w,h,&context,error),"C ABI accepted aliased sources");
        require(totk_mako_context_batch(borrowed(a),borrowed(b),abiOutputs.data(),3,w,h,&context,error),error);
        require(totk_mako_precision(context)==0,"C ABI precision reporting");
        require(!totk_mako_shutdown(error),"C ABI allowed shutdown with borrowed contexts");
        require(!totk_mako_rebind(context,abiOutputs[0],borrowed(b),error),"C ABI accepted source/output alias");
        for(size_t i=0;i<w*h;++i){uint8_t aa[]={230,20,50,255},bb[]={10,190,210,255};std::memcpy(staging.data+i*4,aa,4);std::memcpy(staging.data+bytes+i*4,bb,4);}
        recorder.execute([&](VkCommandBuffer cmd){before(cmd);
            require(totk_mako_record_batch(context,cmd,times.data(),3,recorder.queries,error),error);after(cmd);});
        for(int pass=0;pass<3;++pass) {
            const auto expected=cpuBlend(model,{230/255.f,20/255.f,50/255.f},{10/255.f,190/255.f,210/255.f},times[pass]);
            for(size_t i=0;i<w*h;++i)for(int c=0;c<3;++c)
                require(std::abs(staging.data[(pass+2)*bytes+i*4+c]/255.f-expected[c])<=1.1f/255,"C ABI generated image disagrees with CPU reference");
        }
        require(totk_mako_rebind(context,borrowed(a),borrowed(b),error),error);
        recorder.execute([&](VkCommandBuffer cmd){before(cmd);
            require(totk_mako_record(context,cmd,0.5f,recorder.queries,error),error);after(cmd);});
        const auto midpoint=cpuBlend(model,{230/255.f,20/255.f,50/255.f},{10/255.f,190/255.f,210/255.f},0.5f);
        for(int c=0;c<3;++c)require(std::abs(staging.data[2*bytes+c]/255.f-midpoint[c])<=1.1f/255,"C ABI single-phase mismatch");

        // The game submits one deadline at a time. The first child computes motion;
        // later children must match the batch exactly without dispatching that analysis
        // again. Reusing the SAME source handles with new captured contents is intentional.
        totk_mako_pair_lease lease{};
        uint64_t finalTicket=100;
        std::vector<uint8_t> lastMidpoint;
        for(unsigned count=1;count<=3;++count) {
            std::array<float,3> phases{};
            for(unsigned i=0;i<count;++i)phases[i]=float(i+1)/float(count+1);
            for(uint32_t y=0;y<h;++y)for(uint32_t x=0;x<w;++x)for(int c=0;c<4;++c) {
                staging.data[(y*w+x)*4+c]=c==3?255:texture(int(x)+int(count)*13,y,c);
                staging.data[bytes+(y*w+x)*4+c]=c==3?255:texture(int(x)+int(count)*13-8,y,c);
            }
            require(totk_mako_rebind(context,borrowed(a),borrowed(b),error),error);
            recorder.execute([&](VkCommandBuffer cmd){before(cmd);
                require(totk_mako_record_batch(context,cmd,phases.data(),count,recorder.queries,error),error);after(cmd);});
            const std::vector<uint8_t> expected(staging.data+2*bytes,staging.data+(2+count)*bytes);
            if(count==3)lastMidpoint.assign(expected.begin()+bytes,expected.begin()+2*bytes);
            require(totk_mako_rebind(context,borrowed(a),borrowed(b),error),error);
            require(totk_mako_pair_begin(&lease,count*2,count*2+1),"new capture lease");
            for(unsigned i=0;i<count;++i) {
                require(totk_mako_pair_recorded(&lease,i),"incremental child reservation");
                DispatchCount dispatches;
                recorder.execute([&](VkCommandBuffer cmd){if(!i)before(cmd);
                    require(totk_mako_record_phase(context,cmd,i,phases[i],recorder.queries,error),error);after(cmd);});
                require(i ? dispatches.count()==2 : dispatches.count()>2,"incremental phase recomputed or omitted motion analysis");
                uint64_t stamps[2]{};
                check(vkGetQueryPoolResults(gpu.device,recorder.queries,0,2,sizeof(stamps),stamps,sizeof(uint64_t),VK_QUERY_RESULT_64_BIT),"per-child model timestamps");
                require(stamps[1]>stamps[0],"missing incremental child timestamps");
                require(totk_mako_pair_submitted(&lease,i,++finalTicket),"incremental final ticket");
                require(totk_mako_pair_retired(&lease,i,finalTicket),"incremental final reader retirement");
                require(!totk_mako_pair_idle(&lease),"first completion dropped the sibling producer lease");
                require(std::equal(expected.begin(),expected.begin()+(i+1)*bytes,staging.data+2*bytes),"incremental images differ from batch, or overwrite earlier sibling output");
                require(!totk_mako_record_phase(context,recorder.command,i,phases[i],recorder.queries,error),"duplicate incremental output accepted");
            }
            totk_mako_pair_end(&lease);totk_mako_pair_end(&lease);
            require(totk_mako_pair_idle(&lease),"finished capture did not release producer lease");
            std::cout<<"Incremental C ABI: "<<count<<" output(s), exact batch pixels, only first phase computes motion\n";
        }

        // Queue all siblings before any CPU fence wait, using independent queries
        // and primary command buffers just like separate deadline submissions.
        const std::vector<uint8_t> queuedExpected(staging.data+2*bytes,staging.data+5*bytes);
        require(totk_mako_rebind(context,borrowed(a),borrowed(b),error),error);
        require(totk_mako_pair_begin(&lease,8,9),"queued sibling lease");
        {
            std::array<std::unique_ptr<Recorder>,3> siblings;
            std::array<uint64_t,3> tickets{};
            for(auto& sibling:siblings)sibling=std::make_unique<Recorder>(gpu);
            for(unsigned i=0;i<3;++i) {
                auto& sibling=*siblings[i];
                require(totk_mako_pair_recorded(&lease,i),"queued child reservation");
                sibling.begin();if(!i)before(sibling.command);
                require(totk_mako_record_phase(context,sibling.command,i,float(i+1)/4,sibling.queries,error),error);
                readOutput(sibling.command,i);hostVisible(sibling.command);
                sibling.submit();tickets[i]=++finalTicket;
                require(totk_mako_pair_submitted(&lease,i,tickets[i]),"queued child's covering ticket");
            }
            totk_mako_pair_end(&lease);
            require(!totk_mako_pair_idle(&lease),"queued readers were released before completion");
            for(unsigned i=0;i<3;++i) {
                siblings[i]->wait();
                require(totk_mako_pair_retired(&lease,i,tickets[i]),"queued child retirement");
            }
            require(totk_mako_pair_idle(&lease),"queued readers did not drain");
            require(std::equal(queuedExpected.begin(),queuedExpected.end(),staging.data+2*bytes),"queued siblings differ from batch without CPU waits");
        }

        // A model fence can finish while a real downstream output reader remains
        // queued. Keep that copy behind a host-signaled Vulkan event so this ownership
        // check does not depend on CPU/GPU speed or a polling delay.
        require(totk_mako_rebind(context,borrowed(a),borrowed(b),error),error);
        require(totk_mako_pair_begin(&lease,10,11) && totk_mako_pair_recorded(&lease,0),"delayed-reader lease");
        recorder.execute([&](VkCommandBuffer cmd){before(cmd);
            require(totk_mako_record_phase(context,cmd,0,0.5f,recorder.queries,error),error);});
        const uint64_t modelOnlyTicket=++finalTicket, coveringTicket=++finalTicket;
        require(vkGetFenceStatus(gpu.device,recorder.fence)==VK_SUCCESS,"model fence did not finish");
        {
            Recorder reader(gpu);
            ReaderGate gate(gpu); // Signals and drains before reader destruction on failures too.
            reader.begin();gate.hold(reader.command);after(reader.command);reader.submit();
            require(totk_mako_pair_submitted(&lease,0,coveringTicket),"downstream reader covering ticket");
            totk_mako_pair_end(&lease);
            require(vkGetFenceStatus(gpu.device,reader.fence)==VK_NOT_READY,"test failed to keep a real reader pending");
            require(!totk_mako_pair_retired(&lease,0,modelOnlyTicket),"model-only completion retired a downstream reader");
            require(!totk_mako_pair_idle(&lease) && !totk_mako_pair_begin(&lease,12,13),"old reader permitted descriptor rebind");
            gate.release();reader.wait();
            require(std::equal(lastMidpoint.begin(),lastMidpoint.end(),staging.data+2*bytes),"downstream reader observed changed output contents");
            require(totk_mako_pair_retired(&lease,0,coveringTicket) && totk_mako_pair_idle(&lease),"final covering fence did not release the pair");
        }

        // Discard a recorded primary before queue submission. Recording has advanced
        // CPU layout state, so abandon must poison both Runtime and ownership lease;
        // resetting descriptors alone cannot make this speculative context reusable.
        totk_mako_retire(context);
        require(totk_mako_context_batch(borrowed(a),borrowed(b),abiOutputs.data(),3,w,h,&context,error),error);
        require(totk_mako_pair_begin(&lease,12,13) && totk_mako_pair_recorded(&lease,0),"abandoned-recording lease");
        recorder.begin();
        require(totk_mako_record_phase(context,recorder.command,0,0.5f,recorder.queries,error),error);
        check(vkEndCommandBuffer(recorder.command),"end discarded recording");
        require(totk_mako_abandon(context,error) && totk_mako_pair_abandon(&lease,0),"abandon unsent recording");
        require(!totk_mako_record_phase(context,recorder.command,1,0.75f,recorder.queries,error),"abandoned Runtime recorded another phase");
        require(!totk_mako_rebind(context,borrowed(a),borrowed(b),error),"abandoned Runtime reused speculative layouts");
        require(!totk_mako_pair_begin(&lease,14,15),"abandoned lease reused without retiring Runtime");
        check(vkResetCommandBuffer(recorder.command,0),"discard poisoned command buffer");
        totk_mako_retire(context);
        require(totk_mako_context_batch(borrowed(a),borrowed(b),abiOutputs.data(),3,w,h,&context,error),error);
        lease={};require(totk_mako_pair_begin(&lease,14,15),"fresh Runtime lease after abandoned recording");
        recorder.execute([&](VkCommandBuffer cmd){before(cmd);
            require(totk_mako_record_phase(context,cmd,0,0.5f,recorder.queries,error),error);after(cmd);});
        require(std::equal(lastMidpoint.begin(),lastMidpoint.end(),staging.data+2*bytes),"fresh Runtime after abandoned recording has stale layouts or pixels");
        totk_mako_pair_end(&lease);
        totk_mako_retire(context);require(totk_mako_precision(context)==-1,"retired context remained active");
        require(totk_mako_shutdown(error),error);
        // Every exposed flow/quality/precision setting executes real shaders and the model.
        unsigned cases=0,halfCases=0;
        for(bool perf:{false,true})for(float scale:{0.25f,0.5f,0.75f,1.0f})for(int precision=0;precision<=(gpu.halfEnabled?1:0);++precision){
            Options choice;choice.performance=perf;choice.flow=scale;choice.half=precision!=0;
            Runtime variant(gpu.physical,gpu.device,model,w,h,{a.frame(),b.frame()},frames,choice);
            for(size_t i=0;i<w*h;++i){uint8_t aa[]={230,20,50,255},bb[]={10,190,210,255};std::memcpy(staging.data+i*4,aa,4);std::memcpy(staging.data+bytes+i*4,bb,4);}
            auto checkBlend=[&](std::span<const float> phases){
                pair(variant,phases,before,after);
                for(size_t pass=0;pass<phases.size();++pass){
                    const auto expected=cpuBlend(model,{230/255.f,20/255.f,50/255.f},{10/255.f,190/255.f,210/255.f},phases[pass]);
                    for(size_t i=0;i<w*h;++i)for(int c=0;c<3;++c)
                        require(std::abs(staging.data[(pass+2)*bytes+i*4+c]/255.f-expected[c])<=1.1f/255,"settings matrix disagrees with learned CPU reference");
                }
                const std::vector<uint8_t> batch(staging.data+2*bytes,staging.data+(2+phases.size())*bytes);
                variant.rebind({a.frame(),b.frame()});
                for(unsigned i=0;i<phases.size();++i) {
                    DispatchCount dispatches;
                    recorder.execute([&](VkCommandBuffer cmd){if(!i)before(cmd);
                        variant.recordPhase(cmd,i,phases[i],recorder.queries);after(cmd);});
                    require(i ? dispatches.count()==2 : dispatches.count()>2,"settings matrix incremental analysis dispatch count");
                    require(std::equal(batch.begin(),batch.begin()+(i+1)*bytes,staging.data+2*bytes),"settings matrix incremental pixels differ from batch");
                }
            };
            const std::array<float,1> two{0.5f};checkBlend(two);
            const std::array<float,2> three{1.f/3,2.f/3};checkBlend(three);
            const std::array<float,3> four{0.25f,0.5f,0.75f};checkBlend(four);
            const std::array<float,3> adaptive{0.137f,0.571f,0.913f};checkBlend(adaptive);
            for(uint32_t y=0;y<h;++y)for(uint32_t x=0;x<w;++x)for(int c=0;c<4;++c){
                staging.data[(y*w+x)*4+c]=c==3?255:texture(x,y,c);
                staging.data[bytes+(y*w+x)*4+c]=c==3?255:texture(int(x)-8,y,c);
            }
            pair(variant,four,before,after);
            double errorSquared=0;
            for(uint32_t y=16;y<h-16;++y)for(uint32_t x=24;x<w-24;++x)for(int c=0;c<3;++c){
                size_t i=(y*w+x)*4+c;errorSquared+=std::pow(staging.data[3*bytes+i]-double(texture(int(x)-4,y,c)),2);
            }
            require(errorSquared<crossfadeError,"settings matrix motion failed to improve on crossfade");
            ++cases;if(variant.halfPrecision())++halfCases;
            std::cout<<"Matrix performance="<<perf<<" flow="<<scale<<" half-requested="<<precision<<" half-active="<<variant.halfPrecision()<<" translation-error="<<errorSquared<<'\n';
        }
        std::cout<<"Settings matrix: "<<cases<<" cases, "<<halfCases<<" actual FP16 cases; each at 2x/3x/4x/arbitrary phases, batch and separate incremental submissions\n";
        std::cout<<"PASS: learned blend, motion, odd extents, exact batch/incremental pixels, new capture serials on reused handles, producer lease, downstream-reader fences, abandoned recording, per-child timestamps and analysis dispatch count\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
