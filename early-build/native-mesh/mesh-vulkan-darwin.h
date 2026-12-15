/* Load the same Vulkan workload through the on-device Turnip ICD on iOS. */
#ifndef DADA_VK_DISPATCH_H
#define DADA_VK_DISPATCH_H

#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>
#include <dlfcn.h>

#define DADA_VK_GLOBAL(X)  \
    X(vkCreateInstance)

#define DADA_VK_INSTANCE(X)  \
    X(vkCreateDevice) \
    X(vkDestroyInstance) \
    X(vkEnumeratePhysicalDevices) \
    X(vkGetPhysicalDeviceMemoryProperties) \
    X(vkGetPhysicalDeviceProperties) \
    X(vkGetPhysicalDeviceQueueFamilyProperties)

#define DADA_VK_DEVICE(X)  \
    X(vkAllocateCommandBuffers) \
    X(vkAllocateDescriptorSets) \
    X(vkAllocateMemory) \
    X(vkBeginCommandBuffer) \
    X(vkBindBufferMemory) \
    X(vkBindImageMemory) \
    X(vkCmdBeginRenderPass) \
    X(vkCmdBindDescriptorSets) \
    X(vkCmdBindIndexBuffer) \
    X(vkCmdBindPipeline) \
    X(vkCmdBindVertexBuffers) \
    X(vkCmdCopyBuffer) \
    X(vkCmdCopyBufferToImage) \
    X(vkCmdCopyImageToBuffer) \
    X(vkCmdDispatch) \
    X(vkCmdDrawIndexed) \
    X(vkCmdEndRenderPass) \
    X(vkCmdPipelineBarrier) \
    X(vkCmdResetQueryPool) \
    X(vkCmdWriteTimestamp) \
    X(vkCreateBuffer) \
    X(vkCreateCommandPool) \
    X(vkCreateComputePipelines) \
    X(vkCreateDescriptorPool) \
    X(vkCreateDescriptorSetLayout) \
    X(vkCreateFence) \
    X(vkCreateFramebuffer) \
    X(vkCreateGraphicsPipelines) \
    X(vkCreateImage) \
    X(vkCreateImageView) \
    X(vkCreatePipelineLayout) \
    X(vkCreateQueryPool) \
    X(vkCreateRenderPass) \
    X(vkCreateSampler) \
    X(vkCreateShaderModule) \
    X(vkDestroyBuffer) \
    X(vkDestroyCommandPool) \
    X(vkDestroyDescriptorPool) \
    X(vkDestroyDescriptorSetLayout) \
    X(vkDestroyDevice) \
    X(vkDestroyFence) \
    X(vkDestroyFramebuffer) \
    X(vkDestroyImage) \
    X(vkDestroyImageView) \
    X(vkDestroyPipeline) \
    X(vkDestroyPipelineLayout) \
    X(vkDestroyQueryPool) \
    X(vkDestroyRenderPass) \
    X(vkDestroySampler) \
    X(vkDestroyShaderModule) \
    X(vkEndCommandBuffer) \
    X(vkFreeMemory) \
    X(vkGetBufferMemoryRequirements) \
    X(vkGetDeviceQueue) \
    X(vkGetImageMemoryRequirements) \
    X(vkGetQueryPoolResults) \
    X(vkMapMemory) \
    X(vkQueueSubmit) \
    X(vkResetCommandBuffer) \
    X(vkResetFences) \
    X(vkUnmapMemory) \
    X(vkUpdateDescriptorSets) \
    X(vkWaitForFences)

#define DADA_DECLARE(name) static PFN_##name name;
DADA_VK_GLOBAL(DADA_DECLARE)
DADA_VK_INSTANCE(DADA_DECLARE)
DADA_VK_DEVICE(DADA_DECLARE)
#undef DADA_DECLARE

static PFN_vkGetInstanceProcAddr get_instance_proc;
static PFN_vkGetDeviceProcAddr get_device_proc;

static PFN_vkVoidFunction require_vk_proc(PFN_vkVoidFunction proc, const char *name) {
    if (!proc) {
        fprintf(stderr, "mesh-vulkan: missing entry point %s\n", name);
        exit(2);
    }
    return proc;
}

static void vk_load_global(void) {
    void *turnip = dlopen("/redwood/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib", RTLD_LOCAL | RTLD_NOW);
    if (!turnip) {
        fprintf(stderr, "mesh-vulkan: dlopen Turnip: %s\n", dlerror());
        exit(2);
    }
    get_instance_proc = (PFN_vkGetInstanceProcAddr)dlsym(turnip, "vk_icdGetInstanceProcAddr");
    if (!get_instance_proc) {
        fputs("mesh-vulkan: missing Turnip ICD interface\n", stderr);
        exit(2);
    }
#define DADA_LOAD(name) name = (PFN_##name) require_vk_proc(get_instance_proc(VK_NULL_HANDLE, #name), #name);
    DADA_VK_GLOBAL(DADA_LOAD)
#undef DADA_LOAD
}

static void vk_load_instance(VkInstance instance) {
    get_device_proc = (PFN_vkGetDeviceProcAddr)
        require_vk_proc(get_instance_proc(instance, "vkGetDeviceProcAddr"), "vkGetDeviceProcAddr");
#define DADA_LOAD(name) name = (PFN_##name) require_vk_proc(get_instance_proc(instance, #name), #name);
    DADA_VK_INSTANCE(DADA_LOAD)
#undef DADA_LOAD
}

static void vk_load_device(VkDevice device) {
#define DADA_LOAD(name) name = (PFN_##name) require_vk_proc(get_device_proc(device, #name), #name);
    DADA_VK_DEVICE(DADA_LOAD)
#undef DADA_LOAD
}

#endif
