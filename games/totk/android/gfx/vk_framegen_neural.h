/* MIT. Same-device, renderer-owned multi-output interpolation backends. */
#pragma once
#include "vk_int.h"
enum { VK_FG_NEURAL_NONE, VK_FG_NEURAL_LSFG, VK_FG_NEURAL_MAKO };
int vk_fg_neural_requested(void);
int vk_fg_neural_active(void);
int vk_fg_neural_final_scene(void); /* MAKO consumes display-encoded real images, including HUD. */
void vk_fg_neural_device(PFN_vkGetInstanceProcAddr loader);
int vk_fg_neural_capture(unsigned source,VkImage image,VkImageView raw_view,
    VkFormat raw_format,uint32_t width,uint32_t height);
int vk_fg_neural_interpolate(unsigned previous,unsigned current,unsigned output,float phase,
    VkImage *image,VkImageView *view);
/* The exact final submit covers model writes AND every downstream output read. */
void vk_fg_neural_submitted(unsigned output,uint64_t ticket);
int vk_fg_neural_complete(unsigned output);
void vk_fg_neural_tick(int scene);
void vk_fg_neural_stats(void);
