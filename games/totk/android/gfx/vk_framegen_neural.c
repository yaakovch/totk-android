/* MIT. No private queue, queue waits, external-device transport or fallback engine.
 * The renderer owns source references, command recording, GPU-cost accounting,
 * presentation and the covering submit ticket. Models only record into its CB. */
#include "vk_framegen_neural.h"
#include "vk_framegen.h"
#include "vk_overlay.h"
#include "framegen_output.h"
#include "framegen_status_log.h"
#include <math.h>
static _Atomic int selected=-1;
int vk_fg_neural_requested(void) {
    int value=atomic_load_explicit(&selected,memory_order_acquire);
    if (value>=0) return value;
    const char *mode=getenv("TOTK_FRAMEGEN"),*engine=getenv("TOTK_FRAMEGEN_ENGINE");
    const char *slots=getenv("TOTK_FG_ADAPTIVE_SLOTS");
    value=0;
    if (mode && !strcmp(mode,"adaptive") && slots && !strcmp(slots,"0") &&
            fg_output_parse_target(getenv("TOTK_FG_OUTPUT_HZ"))>0 && engine)
        value=!strcmp(engine,"lsfg") ? VK_FG_NEURAL_LSFG :
            !strcmp(engine,"mako") ? VK_FG_NEURAL_MAKO : 0;
    int expected=-1;
    if (!atomic_compare_exchange_strong_explicit(&selected,&expected,value,
            memory_order_release,memory_order_acquire)) return expected;
    return value;
}
int vk_fg_neural_final_scene(void) { return vk_fg_neural_requested()==VK_FG_NEURAL_MAKO; }

#if defined(__ANDROID__) && defined(TOTK_ANDROID_APP)
#include "../third_party/lsfg/api.h"
#include "../third_party/mako/api.h"
#include <dlfcn.h>
#include <unistd.h>
extern const char *runtime_android_private_files(void);
enum { NEURAL_SOURCES=4 };
typedef struct { totk_lsfg_image image; uint32_t w,h; } neural_source;
typedef struct {
    totk_lsfg_image image,bound[2];
    VkDeviceMemory memory;
    VkQueryPool query;
    uint32_t w,h;
    int32_t context;
    int context_valid,pending;
    uint64_t ticket;
} neural_output;
static struct {
    pthread_mutex_t mu;
    _Atomic int live,refused;
    void *library;
    int engine,performance,prefer_half;
    float flow;
    unsigned queries;
    __typeof__(&totk_lsfg_initialize_v2) ls_init;
    __typeof__(&totk_lsfg_context) ls_context;
    __typeof__(&totk_lsfg_rebind) ls_rebind;
    __typeof__(&totk_lsfg_retire) ls_retire;
    __typeof__(&totk_lsfg_record) ls_record;
    __typeof__(&totk_lsfg_shader_set) ls_set;
    __typeof__(&totk_mako_initialize) mk_init;
    __typeof__(&totk_mako_context) mk_context;
    __typeof__(&totk_mako_rebind) mk_rebind;
    __typeof__(&totk_mako_retire) mk_retire;
    __typeof__(&totk_mako_record) mk_record;
    __typeof__(&totk_mako_precision) mk_precision;
    neural_source source[NEURAL_SOURCES];
    neural_output output[VK_PRESENT_SLOT_CAPACITY];
    uint64_t recorded,completed,missing;
    double sum_ms,max_ms;
    char error[256];
} N={.mu=PTHREAD_MUTEX_INITIALIZER};
static const char *engine_name(void) { return N.engine==VK_FG_NEURAL_MAKO ? "MAKO" : "LSFG"; }
static void refuse(const char *why) {
    if (!atomic_exchange_explicit(&N.refused,1,memory_order_acq_rel))
        FG_STATUS_LOG("[framegen-neural] engine=%s refused: %s; real-only output, no different-engine fallback",engine_name(),why);
}
static int binary_option(const char *name,int fallback,int *value) {
    const char *s=getenv(name);
    if (!s) { *value=fallback; return 1; }
    if (!strcmp(s,"0") || !strcmp(s,"1")) { *value=*s=='1'; return 1; }
    snprintf(N.error,sizeof N.error,"%s must be 0 or 1",name); return 0;
}
static totk_mako_image mako_image(totk_lsfg_image image) {
    return (totk_mako_image){image.image,image.view,image.format};
}
static int same_image(totk_lsfg_image a,totk_lsfg_image b) {
    return a.image==b.image && a.view==b.view && a.format==b.format;
}
void vk_fg_neural_device(PFN_vkGetInstanceProcAddr loader) {
    N.engine=vk_fg_neural_requested();
    if (!N.engine) return;
    const char *files=runtime_android_private_files(); char path[1200];
    if (!files || snprintf(path,sizeof path,"%s/%s",files,
            N.engine==VK_FG_NEURAL_MAKO ? "mako" : "lsfg/Lossless.dll")>=(int)sizeof path || access(path,R_OK)) {
        refuse("import the selected engine's model files in Graphics > Generation"); return;
    }
    const char *perf=N.engine==VK_FG_NEURAL_MAKO ? "TOTK_MAKO_PERF" : "TOTK_LSFG_PERF";
    const char *half=N.engine==VK_FG_NEURAL_MAKO ? "TOTK_MAKO_FP16" : "TOTK_LSFG_FP16";
    const char *flow=getenv(N.engine==VK_FG_NEURAL_MAKO ? "TOTK_MAKO_FLOW" : "TOTK_LSFG_FLOW");
    if (!binary_option(perf,1,&N.performance) || !binary_option(half,1,&N.prefer_half)) { refuse(N.error); return; }
    N.flow=.5f;
    if (flow) {
        if (!strcmp(flow,"0.25")) N.flow=.25f;
        else if (!strcmp(flow,"0.5")) N.flow=.5f;
        else if (!strcmp(flow,"0.75")) N.flow=.75f;
        else if (!strcmp(flow,"1.0") || !strcmp(flow,"1")) N.flow=1.f;
        else { refuse("flow scale must be 0.25, 0.5, 0.75 or 1.0"); return; }
    }
    if (!V.timestamp_bits || !isfinite(V.props.limits.timestampPeriod) || V.props.limits.timestampPeriod<=0) {
        refuse("selected graphics queue has no valid GPU timestamps"); return;
    }
    N.library=dlopen(N.engine==VK_FG_NEURAL_MAKO ? "libtotk_mako.so" : "libtotk_lsfg.so",RTLD_NOW|RTLD_LOCAL);
    if (!N.library) { refuse("packaged engine library unavailable"); return; }
#define LOAD(field,symbol) do { N.field=(__typeof__(N.field))dlsym(N.library,symbol); \
    if (!N.field) { refuse("packaged engine ABI unavailable: " symbol); return; } } while (0)
    int ok;
    if (N.engine==VK_FG_NEURAL_MAKO) {
        LOAD(mk_init,"totk_mako_initialize"); LOAD(mk_context,"totk_mako_context");
        LOAD(mk_rebind,"totk_mako_rebind"); LOAD(mk_retire,"totk_mako_retire");
        LOAD(mk_record,"totk_mako_record"); LOAD(mk_precision,"totk_mako_precision");
        N.queries=TOTK_MAKO_TIMESTAMPS;
        ok=N.mk_init(loader,V.inst,V.pd,V.dev,path,N.performance,N.flow,
            N.prefer_half && V.has_shader_float16,N.error);
    } else {
        LOAD(ls_init,"totk_lsfg_initialize_v2"); LOAD(ls_context,"totk_lsfg_context");
        LOAD(ls_rebind,"totk_lsfg_rebind"); LOAD(ls_retire,"totk_lsfg_retire");
        LOAD(ls_record,"totk_lsfg_record"); LOAD(ls_set,"totk_lsfg_shader_set");
        N.queries=TOTK_LSFG_TIMESTAMPS;
        unsigned features=(V.has_shader_float16 ? TOTK_LSFG_FEATURE_FLOAT16:0) |
            (V.has_image_extended_formats ? TOTK_LSFG_FEATURE_STORAGE_EXTENDED_FORMATS:0) |
            (V.has_image_write_without_format ? TOTK_LSFG_FEATURE_STORAGE_WRITE_WITHOUT_FORMAT:0);
        ok=N.ls_init(loader,V.inst,V.pd,V.dev,V.queue,V.qfam,V.has_null_descriptor,
            path,N.performance,N.flow,features,N.prefer_half,N.error);
    }
#undef LOAD
    if (!ok) { refuse(N.error); return; }
    atomic_store_explicit(&N.live,1,memory_order_release);
    FG_STATUS_LOG("[framegen-neural] engine=%s model-ready perf=%d flow=%.2f prefer-fp16=%d enabled-float16=%d input=%s; same VkDevice/queue, renderer submissions and full GPU budget; one real-frame interpolation delay",
        engine_name(),N.performance,N.flow,N.prefer_half,V.has_shader_float16,
        N.engine==VK_FG_NEURAL_MAKO ? "display-encoded SDR with HUD" : "pre-UI HDR with retained HUD");
}
int vk_fg_neural_active(void) {
    return vk_fg_neural_requested() && atomic_load_explicit(&N.live,memory_order_acquire) &&
        !atomic_load_explicit(&N.refused,memory_order_acquire);
}
int vk_fg_neural_capture(unsigned index,VkImage image,VkImageView view,VkFormat format,uint32_t w,uint32_t h) {
    if (index>=NEURAL_SOURCES || !image || !view || !w || !h || !vk_fg_neural_active()) return 0;
    if (N.engine==VK_FG_NEURAL_LSFG && (w*N.flow<128 || h*N.flow<128)) return 0;
    if (N.engine==VK_FG_NEURAL_MAKO && format!=VK_FORMAT_R8G8B8A8_UNORM && format!=VK_FORMAT_B8G8R8A8_UNORM) {
        refuse("MAKO requires a display-encoded SDR UNORM source view"); return 0;
    }
    pthread_mutex_lock(&N.mu);
    N.source[index]=(neural_source){{image,view,format},w,h};
    pthread_mutex_unlock(&N.mu); return 1;
}
static void output_free(neural_output *o) {
    if (o->context_valid) {
        if (N.engine==VK_FG_NEURAL_MAKO) N.mk_retire(o->context); else N.ls_retire(o->context);
    }
    if (o->image.view) vkDestroyImageView(V.dev,o->image.view,NULL);
    if (o->image.image) vkDestroyImage(V.dev,o->image.image,NULL);
    if (o->memory) vk_memory_release(o->memory,VK_MEMORY_SNAPSHOT);
    if (o->query) vkDestroyQueryPool(V.dev,o->query,NULL);
    *o=(neural_output){0};
}
static int output_prepare(neural_output *o,uint32_t w,uint32_t h) {
    if (o->image.image && o->w==w && o->h==h) return 1;
    output_free(o);
    o->w=w; o->h=h;
    o->image.format=N.engine==VK_FG_NEURAL_MAKO ? VK_FORMAT_R8G8B8A8_UNORM : VK_FORMAT_R16G16B16A16_SFLOAT;
    VkImageCreateInfo ci={VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,.imageType=VK_IMAGE_TYPE_2D,
        .format=o->image.format,.extent={w,h,1},.mipLevels=1,.arrayLayers=1,.samples=VK_SAMPLE_COUNT_1_BIT,
        .tiling=VK_IMAGE_TILING_OPTIMAL,.usage=VK_IMAGE_USAGE_STORAGE_BIT|VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT};
    if (vkCreateImage(V.dev,&ci,NULL,&o->image.image)!=VK_SUCCESS) goto fail;
    VkMemoryRequirements req; vkGetImageMemoryRequirements(V.dev,o->image.image,&req);
    int type=vk_pick_type(req.memoryTypeBits,VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
    if (type<0) goto fail;
    VkMemoryAllocateInfo ai={VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,.allocationSize=req.size,.memoryTypeIndex=(uint32_t)type};
    if (vk_memory_allocate(&ai,&o->memory,VK_MEMORY_SNAPSHOT)!=VK_SUCCESS ||
            vkBindImageMemory(V.dev,o->image.image,o->memory,0)!=VK_SUCCESS) goto fail;
    VkImageViewCreateInfo vi={VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,.image=o->image.image,
        .viewType=VK_IMAGE_VIEW_TYPE_2D,.format=o->image.format,.subresourceRange={VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1}};
    if (vkCreateImageView(V.dev,&vi,NULL,&o->image.view)!=VK_SUCCESS) goto fail;
    VkQueryPoolCreateInfo qi={VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO,.queryType=VK_QUERY_TYPE_TIMESTAMP,.queryCount=N.queries};
    if (vkCreateQueryPool(V.dev,&qi,NULL,&o->query)!=VK_SUCCESS) goto fail;
    return 1;
fail:
    output_free(o); refuse("model output allocation failed"); return 0;
}
int vk_fg_neural_interpolate(unsigned previous,unsigned current,unsigned slot,float phase,VkImage *image,VkImageView *view) {
    if (previous>=NEURAL_SOURCES || current>=NEURAL_SOURCES || previous==current ||
            slot>=VK_PRESENT_SLOT_CAPACITY || !image || !view || !isfinite(phase) || phase<=0 || phase>=1 ||
            !vk_fg_neural_active()) return 0;
    pthread_mutex_lock(&N.mu);
    neural_source *a=&N.source[previous],*b=&N.source[current]; neural_output *o=&N.output[slot];
    int ok=0;
    if (o->pending || !a->image.image || !b->image.image || a->w!=b->w || a->h!=b->h) goto done;
    if (!output_prepare(o,b->w,b->h)) goto done;
    if (!o->context_valid) {
        int made=N.engine==VK_FG_NEURAL_MAKO ?
            N.mk_context(mako_image(a->image),mako_image(b->image),mako_image(o->image),o->w,o->h,&o->context,N.error) :
            N.ls_context(a->image,b->image,o->image,o->w,o->h,&o->context,N.error);
        if (!made) { refuse(N.error); goto done; }
        o->context_valid=1;
        char shader[256];
        if (N.engine==VK_FG_NEURAL_LSFG) (void)N.ls_set(shader);
        else snprintf(shader,sizeof shader,"%s motion / FP32 learned blend",N.mk_precision(o->context)>0 ? "FP16" : "FP32");
        FG_STATUS_LOG("[framegen-neural-context] engine=%s slot=%u extent=%ux%u shader=%s",engine_name(),slot,o->w,o->h,shader);
    } else if (!same_image(o->bound[0],a->image) || !same_image(o->bound[1],b->image)) {
        int rebound=N.engine==VK_FG_NEURAL_MAKO ? N.mk_rebind(o->context,mako_image(a->image),mako_image(b->image),N.error) :
            N.ls_rebind(o->context,a->image,b->image,N.error);
        if (!rebound) { refuse(N.error); goto done; }
    }
    o->bound[0]=a->image; o->bound[1]=b->image;
    VkCommandBuffer cb=vk_cb(); vkCmdResetQueryPool(cb,o->query,0,N.queries);
    int recorded=N.engine==VK_FG_NEURAL_MAKO ? N.mk_record(o->context,VK_SECTION_CB(cb),phase,o->query,N.error) :
        N.ls_record(o->context,VK_SECTION_CB(cb),phase,o->query,N.error);
    if (!recorded) { refuse(N.error); goto done; }
    o->pending=1; o->ticket=0; N.recorded++;
    *image=o->image.image; *view=o->image.view; ok=1;
done:
    pthread_mutex_unlock(&N.mu); return ok;
}
void vk_fg_neural_submitted(unsigned slot,uint64_t ticket) {
    if (!vk_fg_neural_requested() || slot>=VK_PRESENT_SLOT_CAPACITY) return;
    pthread_mutex_lock(&N.mu);
    neural_output *o=&N.output[slot];
    if (o->pending && !o->ticket && ticket) o->ticket=ticket;
    else if (o->pending) refuse("missing or duplicate final output submit ticket");
    pthread_mutex_unlock(&N.mu);
}
int vk_fg_neural_complete(unsigned slot) {
    if (!vk_fg_neural_requested()) return 1;
    if (slot>=VK_PRESENT_SLOT_CAPACITY) return 0;
    pthread_mutex_lock(&N.mu);
    neural_output *o=&N.output[slot]; int ok=0;
    if (!o->pending || !o->ticket || !mtl_wait(o->ticket,0)) goto done;
    uint64_t time[TOTK_LSFG_TIMESTAMPS];
    VkResult result=vkGetQueryPoolResults(V.dev,o->query,0,N.queries,sizeof time,time,sizeof(uint64_t),VK_QUERY_RESULT_64_BIT);
    uint64_t mask=V.timestamp_bits>=64 ? UINT64_MAX : (UINT64_C(1)<<V.timestamp_bits)-1;
    double ms=result==VK_SUCCESS ? (double)((time[N.queries-1]-time[0])&mask)*V.props.limits.timestampPeriod/1e6 : NAN;
    ok=isfinite(ms) && ms>0;
    if (ok) { N.completed++; N.sum_ms+=ms; if (ms>N.max_ms) N.max_ms=ms; } else N.missing++;
    /* The exact covering fence, independently of timestamp availability, owns
     * resource reuse. Missing timing refuses the generated image, never counts as zero. */
    o->pending=0; o->ticket=0;
done:
    pthread_mutex_unlock(&N.mu); return ok;
}
void vk_fg_neural_tick(int scene) {
    if (!vk_fg_neural_requested()) return;
    vk_overlay_set_framegen(N.engine==VK_FG_NEURAL_MAKO ? VK_OVERLAY_FG_MAKO : VK_OVERLAY_FG_LSFG,
        VK_OVERLAY_FG_INTERP,atomic_load(&N.refused) ? VK_OVERLAY_FG_REFUSED :
        !scene || !atomic_load(&N.live) ? VK_OVERLAY_FG_WARMUP : VK_OVERLAY_FG_ACTIVE,0,0);
    if (N.engine==VK_FG_NEURAL_LSFG) vk_overlay_set_lsfg_model(3,1,N.performance);
}
void vk_fg_neural_stats(void) {
    if (!vk_fg_neural_requested()) return;
    pthread_mutex_lock(&N.mu);
    FG_STATUS_LOG("[framegen-neural-stats] engine=%s recorded=%llu timed=%llu timing-missing=%llu model-gpu-mean=%.3fms model-gpu-max=%.3fms; model completion only, not presented FPS",
        engine_name(),(unsigned long long)N.recorded,(unsigned long long)N.completed,(unsigned long long)N.missing,
        N.completed ? N.sum_ms/N.completed : 0,N.max_ms);
    pthread_mutex_unlock(&N.mu);
}
#else
void vk_fg_neural_device(PFN_vkGetInstanceProcAddr p) { (void)p; }
int vk_fg_neural_active(void) { return 0; }
int vk_fg_neural_capture(unsigned s,VkImage i,VkImageView v,VkFormat f,uint32_t w,uint32_t h) {
    (void)s;(void)i;(void)v;(void)f;(void)w;(void)h;return 0;
}
int vk_fg_neural_interpolate(unsigned a,unsigned b,unsigned s,float p,VkImage *i,VkImageView *v) {
    (void)a;(void)b;(void)s;(void)p;(void)i;(void)v;return 0;
}
void vk_fg_neural_submitted(unsigned s,uint64_t t) { (void)s;(void)t; }
int vk_fg_neural_complete(unsigned s) { (void)s;return !vk_fg_neural_requested(); }
void vk_fg_neural_tick(int s) { (void)s; }
void vk_fg_neural_stats(void) {}
#endif
