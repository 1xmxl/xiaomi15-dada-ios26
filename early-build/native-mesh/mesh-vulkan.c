#include "gpu-mix.h"
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#if defined(__APPLE__)
#include "mesh-vulkan-darwin.h"
#else
#include <vulkan/vulkan.h>
#endif
#include "mesh_geometry.h"
#include "mesh_wall_time.h"

enum { WINDOW = 120, WARMUP = 4 };
enum command_recording {
    COMMAND_DEFAULT,
    COMMAND_RERECORD,
    COMMAND_REUSE,
};
static const VkDeviceSize pattern_bytes = TEXELS * TEXELS * sizeof(uint32_t);
static const VkFormat color_format = VK_FORMAT_B8G8R8A8_UNORM;
static const VkFormat depth_format = VK_FORMAT_D32_SFLOAT;

static void fail(const char *message) {
    fprintf(stderr, "mesh-vulkan: %s\n", message);
    exit(2);
}

static void check(VkResult result, const char *call) {
    if (result != VK_SUCCESS) {
        fprintf(stderr, "%s failed (%d)\n", call, result);
        exit(2);
    }
}
#define VK(call) check((call), #call)

typedef struct {
    VkInstance instance;
    VkPhysicalDevice physical;
    VkPhysicalDeviceProperties props;
    VkPhysicalDeviceMemoryProperties memory;
    VkDevice device;
    VkQueue queue;
    uint32_t family, timestamp_bits;
    VkExtent2D extent;
    VkCommandPool pool;
    VkCommandBuffer cmd;
    VkFence fence;
    VkQueryPool queries;
} Context;

typedef struct {
    VkImage image;
    VkDeviceMemory memory;
    VkImageView view;
} Image;

typedef struct {
    VkBuffer buffer;
    VkDeviceMemory memory;
    void *data;
    VkMemoryPropertyFlags properties;
} Buffer;

static uint64_t now_ns(void) {
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) != 0)
        fail("monotonic clock unavailable");
    return (uint64_t)now.tv_sec * 1000000000 + (uint64_t)now.tv_nsec;
}

static unsigned argument(const char *str, unsigned max) {
    char *end;
    unsigned long value = strtoul(str, &end, 10);
    if (!*str || *end || value < 1 || value > max)
        fail("invalid rounds or duration");
    return (unsigned)value;
}

static void *alloc_array(size_t count, size_t element) {
    void *ptr = calloc(count, element);
    if (!ptr)
        fail("allocation failed");
    return ptr;
}

static Context make_context(bool timestamps) {
    Context c = {0};
    VkApplicationInfo app = {VK_STRUCTURE_TYPE_APPLICATION_INFO, .pApplicationName = "Dada indexed mesh",
        .apiVersion = VK_API_VERSION_1_1};
    VkInstanceCreateInfo instance_info = {VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &app};
#if defined(__APPLE__)
    vk_load_global();
#endif
    VK(vkCreateInstance(&instance_info, NULL, &c.instance));
#if defined(__APPLE__)
    vk_load_instance(c.instance);
#endif
    uint32_t device_count = 0;
    VK(vkEnumeratePhysicalDevices(c.instance, &device_count, NULL));
    if (!device_count)
        fail("no Vulkan device");
    VkPhysicalDevice *devices = alloc_array(device_count, sizeof(*devices));
    VK(vkEnumeratePhysicalDevices(c.instance, &device_count, devices));
    for (uint32_t i = 0; i < device_count && !c.physical; ++i) {
        VkPhysicalDeviceProperties props;
        vkGetPhysicalDeviceProperties(devices[i], &props);
        if (props.apiVersion < VK_API_VERSION_1_1)
            continue;
        if (props.deviceType == VK_PHYSICAL_DEVICE_TYPE_CPU)
            continue;
        uint32_t count;
        vkGetPhysicalDeviceQueueFamilyProperties(devices[i], &count, NULL);
        VkQueueFamilyProperties *families = alloc_array(count, sizeof(*families));
        vkGetPhysicalDeviceQueueFamilyProperties(devices[i], &count, families);
        for (uint32_t j = 0; j < count; ++j) {
            if (families[j].queueCount && (families[j].queueFlags & VK_QUEUE_GRAPHICS_BIT)) {
                c.physical = devices[i];
                c.props = props;
                c.family = j;
                c.timestamp_bits = families[j].timestampValidBits;
                break;
            }
        }
        free(families);
    }
    free(devices);
    if (!c.physical)
        fail("no Vulkan 1.1 graphics queue");
    vkGetPhysicalDeviceMemoryProperties(c.physical, &c.memory);
    float priority = 1.0f;
    VkDeviceQueueCreateInfo queue = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
        .queueFamilyIndex = c.family, .queueCount = 1, .pQueuePriorities = &priority};
    VkDeviceCreateInfo device = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .queueCreateInfoCount = 1, .pQueueCreateInfos = &queue};
    VK(vkCreateDevice(c.physical, &device, NULL, &c.device));
#if defined(__APPLE__)
    vk_load_device(c.device);
#endif
    vkGetDeviceQueue(c.device, c.family, 0, &c.queue);
    VkCommandPoolCreateInfo pool = {VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
        .flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT, .queueFamilyIndex = c.family};
    VK(vkCreateCommandPool(c.device, &pool, NULL, &c.pool));
    VkCommandBufferAllocateInfo cmd = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        .commandPool = c.pool, .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY, .commandBufferCount = 1};
    VK(vkAllocateCommandBuffers(c.device, &cmd, &c.cmd));
    VkFenceCreateInfo fence = {VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    VK(vkCreateFence(c.device, &fence, NULL, &c.fence));
    if (timestamps && c.timestamp_bits) {
        VkQueryPoolCreateInfo query = {VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO,
            .queryType = VK_QUERY_TYPE_TIMESTAMP, .queryCount = 2};
        VK(vkCreateQueryPool(c.device, &query, NULL, &c.queries));
    }
    return c;
}

static uint32_t find_memory_type(const Context *c, VkMemoryRequirements requirements, VkMemoryPropertyFlags flags) {
    for (uint32_t type = 0; type < c->memory.memoryTypeCount; ++type) {
        if ((requirements.memoryTypeBits & (1u << type)) &&
            (c->memory.memoryTypes[type].propertyFlags & flags) == flags)
            return type;
    }
    return UINT32_MAX;
}

static VkDeviceMemory allocate(const Context *c, VkMemoryRequirements requirements, uint32_t type) {
    if (type == UINT32_MAX)
        fail("required GPU memory type unavailable");
    VkDeviceMemory result;
    VkMemoryAllocateInfo info = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
        .allocationSize = requirements.size, .memoryTypeIndex = type};
    VK(vkAllocateMemory(c->device, &info, NULL, &result));
    return result;
}

static Buffer make_host_buffer(const Context *c, VkDeviceSize size, VkBufferUsageFlags flags,
    bool prefer_cached, bool report_memory) {
    Buffer b = {0};
    VkBufferCreateInfo info = {VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = size, .usage = flags};
    VK(vkCreateBuffer(c->device, &info, NULL, &b.buffer));
    VkMemoryRequirements req;
    vkGetBufferMemoryRequirements(c->device, b.buffer, &req);
    VkMemoryPropertyFlags host = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    uint32_t type = find_memory_type(c, req, host);
    uint32_t cached = prefer_cached || report_memory
        ? find_memory_type(c, req, host | VK_MEMORY_PROPERTY_HOST_CACHED_BIT) : UINT32_MAX;
    if (prefer_cached && cached != UINT32_MAX)
        type = cached;
    b.memory = allocate(c, req, type);
    b.properties = c->memory.memoryTypes[type].propertyFlags;
    if (report_memory)
        printf("MESH_VK_READBACK_TYPE type=%u flags=0x%x cached_requested=%u cached_available=%u cpu_staging=%u\n",
            type, b.properties, (unsigned)prefer_cached, (unsigned)(cached != UINT32_MAX),
            (unsigned)(prefer_cached && !(b.properties & VK_MEMORY_PROPERTY_HOST_CACHED_BIT)));
    VK(vkBindBufferMemory(c->device, b.buffer, b.memory, 0));
    VK(vkMapMemory(c->device, b.memory, 0, size, 0, &b.data));
    return b;
}

static Buffer make_buffer(const Context *c, VkDeviceSize size, VkBufferUsageFlags usage) {
    return make_host_buffer(c, size, usage, false, false);
}

static Image make_image(const Context *c, VkFormat format, unsigned width, unsigned height,
                        VkImageUsageFlags flags, VkImageAspectFlags aspect) {
    Image img = {0};
    VkImageCreateInfo info = {VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO, .imageType = VK_IMAGE_TYPE_2D,
        .format = format, .extent = {width, height, 1}, .mipLevels = 1, .arrayLayers = 1,
        .samples = VK_SAMPLE_COUNT_1_BIT, .usage = flags};
    VK(vkCreateImage(c->device, &info, NULL, &img.image));
    VkMemoryRequirements req;
    vkGetImageMemoryRequirements(c->device, img.image, &req);
    img.memory = allocate(c, req, find_memory_type(c, req, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT));
    VK(vkBindImageMemory(c->device, img.image, img.memory, 0));
    VkImageViewCreateInfo view = {VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO, .image = img.image,
        .viewType = VK_IMAGE_VIEW_TYPE_2D, .format = format, .subresourceRange = {aspect, 0, 1, 0, 1}};
    VK(vkCreateImageView(c->device, &view, NULL, &img.view));
    return img;
}

static void destroy_buffer(const Context *c, Buffer b) {
    vkUnmapMemory(c->device, b.memory);
    vkDestroyBuffer(c->device, b.buffer, NULL);
    vkFreeMemory(c->device, b.memory, NULL);
}

static void destroy_image(const Context *c, Image img) {
    vkDestroyImageView(c->device, img.view, NULL);
    vkDestroyImage(c->device, img.image, NULL);
    vkFreeMemory(c->device, img.memory, NULL);
}

static void begin_with_flags(const Context *c, VkCommandBufferUsageFlags flags) {
    VK(vkResetCommandBuffer(c->cmd, 0));
    VkCommandBufferBeginInfo info = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, .flags = flags};
    VK(vkBeginCommandBuffer(c->cmd, &info));
}

static void begin(const Context *c) {
    begin_with_flags(c, VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT);
}

static uint64_t submit(const Context *c) {
    VkSubmitInfo info = {VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &c->cmd};
    VK(vkResetFences(c->device, 1, &c->fence));
    VK(vkQueueSubmit(c->queue, 1, &info, c->fence));
    uint64_t submitted = now_ns();
    VK(vkWaitForFences(c->device, 1, &c->fence, VK_TRUE, 5000000000));
    return submitted;
}

static void upload_patterns(const Context *c, const Image patterns[2]) {
    Buffer staging = make_buffer(c, 2 * pattern_bytes, VK_BUFFER_USAGE_TRANSFER_SRC_BIT);
    uint32_t *texels = staging.data;
    for (unsigned y = 0; y < TEXELS; ++y) {
        for (unsigned x = 0; x < TEXELS; ++x) {
            texels[y * TEXELS + x] = ((x / 8) ^ (y / 8)) & 1 ? dark : bright;
            texels[TEXELS * TEXELS + y * TEXELS + x] = occluded;
        }
    }
    begin(c);
    for (unsigned i = 0; i < 2; ++i) {
        VkImageMemoryBarrier barrier = {VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER, .dstAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT,
            .oldLayout = VK_IMAGE_LAYOUT_UNDEFINED, .newLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED, .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
            .image = patterns[i].image, .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}};
        vkCmdPipelineBarrier(c->cmd, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT,
            0, 0, NULL, 0, NULL, 1, &barrier);
        VkBufferImageCopy copy = {.bufferOffset = i * pattern_bytes,
            .imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, .imageExtent = {TEXELS, TEXELS, 1}};
        vkCmdCopyBufferToImage(c->cmd, staging.buffer, patterns[i].image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &copy);
        barrier.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
        barrier.dstAccessMask = VK_ACCESS_SHADER_READ_BIT;
        barrier.oldLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL;
        barrier.newLayout = VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL;
        vkCmdPipelineBarrier(c->cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT,
            0, 0, NULL, 0, NULL, 1, &barrier);
    }
    VK(vkEndCommandBuffer(c->cmd));
    submit(c);
    destroy_buffer(c, staging);
}

static VkRenderPass make_render_pass(const Context *c) {
    VkAttachmentDescription attachments[] = {
        {.format = color_format, .samples = VK_SAMPLE_COUNT_1_BIT, .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR,
            .storeOp = VK_ATTACHMENT_STORE_OP_STORE, .stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE,
            .stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE, .finalLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL},
        {.format = depth_format, .samples = VK_SAMPLE_COUNT_1_BIT, .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR,
            .storeOp = VK_ATTACHMENT_STORE_OP_STORE, .stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE,
            .stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE, .finalLayout = VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL},
    };
    VkAttachmentReference color = {0, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
    VkAttachmentReference depth = {1, VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL};
    VkSubpassDescription subpass = {.pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS,
        .colorAttachmentCount = 1, .pColorAttachments = &color, .pDepthStencilAttachment = &depth};
    VkSubpassDependency dependency = {.srcSubpass = 0, .dstSubpass = VK_SUBPASS_EXTERNAL,
        .srcStageMask = VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT, .dstStageMask = VK_PIPELINE_STAGE_TRANSFER_BIT,
        .srcAccessMask = VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT, .dstAccessMask = VK_ACCESS_TRANSFER_READ_BIT};
    VkRenderPassCreateInfo info = {VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO,
        .attachmentCount = 2, .pAttachments = attachments, .subpassCount = 1, .pSubpasses = &subpass,
        .dependencyCount = 1, .pDependencies = &dependency};
    VkRenderPass pass;
    VK(vkCreateRenderPass(c->device, &info, NULL, &pass));
    return pass;
}

static VkShaderModule shader(const Context *c, const char *path) {
    FILE *file = fopen(path, "rb");
    if (!file || fseek(file, 0, SEEK_END))
        fail("unable to open shader");
    long size = ftell(file);
    if (size < 20 || size > 65536 || size % 4 || fseek(file, 0, SEEK_SET))
        fail("invalid shader size");
    uint32_t *code = alloc_array(1, (size_t)size);
    if (fread(code, 1, (size_t)size, file) != (size_t)size || code[0] != 0x07230203)
        fail("invalid SPIR-V");
    fclose(file);
    VkShaderModuleCreateInfo info = {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = (size_t)size, .pCode = code};
    VkShaderModule module;
    VK(vkCreateShaderModule(c->device, &info, NULL, &module));
    free(code);
    return module;
}

static VkPipeline make_pipeline(const Context *c, VkRenderPass pass, VkPipelineLayout layout) {
#if defined(__APPLE__)
    const char *shader_root = "/redwood/share/";
#else
    const char *shader_root = "";
#endif
    char path[64];
    snprintf(path, sizeof(path), "%smesh.vert.spv", shader_root);
    VkShaderModule vs = shader(c, path);
    snprintf(path, sizeof(path), "%smesh.frag.spv", shader_root);
    VkShaderModule fs = shader(c, path);
    VkPipelineShaderStageCreateInfo stages[] = {
        {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_VERTEX_BIT, .module = vs, .pName = "main"},
        {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_FRAGMENT_BIT, .module = fs, .pName = "main"},
    };
    VkVertexInputBindingDescription binding = {0, sizeof(struct vertex), VK_VERTEX_INPUT_RATE_VERTEX};
    VkVertexInputAttributeDescription attribute = {0, 0, VK_FORMAT_R32G32B32A32_SFLOAT, 0};
    VkPipelineVertexInputStateCreateInfo input = {VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO,
        .vertexBindingDescriptionCount = 1, .pVertexBindingDescriptions = &binding,
        .vertexAttributeDescriptionCount = 1, .pVertexAttributeDescriptions = &attribute};
    VkPipelineInputAssemblyStateCreateInfo assembly = {VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
        .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST};
    const float height = (float)c->extent.height;
    VkViewport viewport = {0, height, (float)c->extent.width, -height, 0, 1};
    VkRect2D scissor = {{0, 0}, c->extent};
    VkPipelineViewportStateCreateInfo view = {VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO,
        .viewportCount = 1, .pViewports = &viewport, .scissorCount = 1, .pScissors = &scissor};
    VkPipelineRasterizationStateCreateInfo raster = {VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,
        .polygonMode = VK_POLYGON_MODE_FILL, .lineWidth = 1};
    VkPipelineMultisampleStateCreateInfo ms = {VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,
        .rasterizationSamples = VK_SAMPLE_COUNT_1_BIT};
    VkPipelineDepthStencilStateCreateInfo depth = {VK_STRUCTURE_TYPE_PIPELINE_DEPTH_STENCIL_STATE_CREATE_INFO,
        .depthTestEnable = VK_TRUE, .depthWriteEnable = VK_TRUE, .depthCompareOp = VK_COMPARE_OP_LESS};
    VkPipelineColorBlendAttachmentState write_color = {.colorWriteMask = VK_COLOR_COMPONENT_R_BIT |
        VK_COLOR_COMPONENT_G_BIT | VK_COLOR_COMPONENT_B_BIT | VK_COLOR_COMPONENT_A_BIT};
    VkPipelineColorBlendStateCreateInfo blend = {VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO,
        .attachmentCount = 1, .pAttachments = &write_color};
    VkGraphicsPipelineCreateInfo info = {VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO,
        .stageCount = 2, .pStages = stages, .pVertexInputState = &input, .pInputAssemblyState = &assembly,
        .pViewportState = &view, .pRasterizationState = &raster, .pMultisampleState = &ms,
        .pDepthStencilState = &depth, .pColorBlendState = &blend, .layout = layout, .renderPass = pass};
    VkPipeline result;
    uint64_t start = now_ns();
    VK(vkCreateGraphicsPipelines(c->device, VK_NULL_HANDLE, 1, &info, NULL, &result));
    printf("MESH_VK_PIPELINE create_us=%.1f cache_handle=none\n", (now_ns() - start) / 1000.0);
    vkDestroyShaderModule(c->device, fs, NULL);
    vkDestroyShaderModule(c->device, vs, NULL);
    return result;
}

typedef struct {
    Image color, depth, patterns[2];
    Buffer vertices, index, readback;
    VkRenderPass pass;
    VkFramebuffer framebuffer;
    VkSampler sampler;
    VkDescriptorSetLayout set_layout;
    VkDescriptorPool descriptors;
    VkDescriptorSet sets[2];
    VkPipelineLayout layout;
    VkPipeline pipeline;
    bool stage_readback;
} Mesh;

static Mesh make_scene(const Context *c, bool prefer_cached_readback, bool report_memory) {
    Mesh m = {0};
    struct vertex geometry[2][CUBES][VERTICES];
    make_mesh(geometry);
    m.vertices = make_buffer(c, sizeof(geometry), VK_BUFFER_USAGE_VERTEX_BUFFER_BIT);
    memcpy(m.vertices.data, geometry, sizeof(geometry));
    m.index = make_buffer(c, sizeof(indices), VK_BUFFER_USAGE_INDEX_BUFFER_BIT);
    memcpy(m.index.data, indices, sizeof(indices));
    VkDeviceSize bytes = (VkDeviceSize)c->extent.width * c->extent.height * sizeof(uint32_t);
    m.readback = make_host_buffer(c, bytes, VK_BUFFER_USAGE_TRANSFER_DST_BIT, prefer_cached_readback, report_memory);
    m.stage_readback = prefer_cached_readback && !(m.readback.properties & VK_MEMORY_PROPERTY_HOST_CACHED_BIT);
    m.color = make_image(c, color_format, c->extent.width, c->extent.height,
        VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT, VK_IMAGE_ASPECT_COLOR_BIT);
    m.depth = make_image(c, depth_format, c->extent.width, c->extent.height,
        VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT, VK_IMAGE_ASPECT_DEPTH_BIT);
    for (unsigned i = 0; i < 2; ++i)
        m.patterns[i] = make_image(c, color_format, TEXELS, TEXELS,
            VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT, VK_IMAGE_ASPECT_COLOR_BIT);
    upload_patterns(c, m.patterns);
    m.pass = make_render_pass(c);
    VkImageView attachments[] = {m.color.view, m.depth.view};
    VkFramebufferCreateInfo framebuffer = {VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, .renderPass = m.pass,
        .attachmentCount = 2, .pAttachments = attachments, .width = c->extent.width, .height = c->extent.height, .layers = 1};
    VK(vkCreateFramebuffer(c->device, &framebuffer, NULL, &m.framebuffer));
    VkSamplerCreateInfo sampler = {VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO};
    VK(vkCreateSampler(c->device, &sampler, NULL, &m.sampler));
    VkDescriptorSetLayoutBinding tex = {0, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 1, VK_SHADER_STAGE_FRAGMENT_BIT, NULL};
    VkDescriptorSetLayoutCreateInfo set = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, .bindingCount = 1, .pBindings = &tex};
    VK(vkCreateDescriptorSetLayout(c->device, &set, NULL, &m.set_layout));
    VkDescriptorPoolSize count = {VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 2};
    VkDescriptorPoolCreateInfo pool = {VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
        .maxSets = 2, .poolSizeCount = 1, .pPoolSizes = &count};
    VK(vkCreateDescriptorPool(c->device, &pool, NULL, &m.descriptors));
    VkDescriptorSetLayout set_layouts[] = {m.set_layout, m.set_layout};
    VkDescriptorSetAllocateInfo sets = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
        .descriptorPool = m.descriptors, .descriptorSetCount = 2, .pSetLayouts = set_layouts};
    VK(vkAllocateDescriptorSets(c->device, &sets, m.sets));
    for (unsigned i = 0; i < 2; ++i) {
        VkDescriptorImageInfo image = {m.sampler, m.patterns[i].view, VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL};
        VkWriteDescriptorSet write = {VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = m.sets[i],
            .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, .pImageInfo = &image};
        vkUpdateDescriptorSets(c->device, 1, &write, 0, NULL);
    }
    VkPipelineLayoutCreateInfo layout = {VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
        .setLayoutCount = 1, .pSetLayouts = &m.set_layout};
    VK(vkCreatePipelineLayout(c->device, &layout, NULL, &m.layout));
    m.pipeline = make_pipeline(c, m.pass, m.layout);
    return m;
}

static void record_readback(const Context *c, const Mesh *m) {
    VkBufferImageCopy copy = {.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, .imageExtent = {c->extent.width, c->extent.height, 1}};
    vkCmdCopyImageToBuffer(c->cmd, m->color.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, m->readback.buffer, 1, &copy);
    VkBufferMemoryBarrier host = {VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER, .srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT,
        .dstAccessMask = VK_ACCESS_HOST_READ_BIT, .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED, .buffer = m->readback.buffer, .size = VK_WHOLE_SIZE};
    vkCmdPipelineBarrier(c->cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0, 0, NULL, 1, &host, 0, NULL);
}

static void encode(const Context *c, const Mesh *m, unsigned cubes, unsigned rounds, bool readback,
    VkCommandBufferUsageFlags flags) {
    begin_with_flags(c, flags);
    if (c->queries) {
        vkCmdResetQueryPool(c->cmd, c->queries, 0, 2);
        vkCmdWriteTimestamp(c->cmd, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, c->queries, 0);
    }
    VkClearValue clear[] = {{.color.float32 = {0, 0, 0, 1}}, {.depthStencil = {1, 0}}};
    VkRenderPassBeginInfo pass = {VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO, .renderPass = m->pass,
        .framebuffer = m->framebuffer, .renderArea = {{0, 0}, c->extent}, .clearValueCount = 2, .pClearValues = clear};
    vkCmdBeginRenderPass(c->cmd, &pass, VK_SUBPASS_CONTENTS_INLINE);
    vkCmdBindPipeline(c->cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, m->pipeline);
    vkCmdBindIndexBuffer(c->cmd, m->index.buffer, 0, VK_INDEX_TYPE_UINT16);
    for (unsigned layer = 0; layer < 2; ++layer) {
        vkCmdBindDescriptorSets(c->cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, m->layout, 0, 1, &m->sets[layer], 0, NULL);
        for (unsigned draw = 0; draw < cubes * rounds; ++draw) {
            VkDeviceSize offset = (layer * CUBES + draw % cubes) * VERTICES * sizeof(struct vertex);
            vkCmdBindVertexBuffers(c->cmd, 0, 1, &m->vertices.buffer, &offset);
            vkCmdDrawIndexed(c->cmd, sizeof(indices) / sizeof(indices[0]), 1, 0, 0, 0);
        }
    }
    vkCmdEndRenderPass(c->cmd);
    if (c->queries)
        vkCmdWriteTimestamp(c->cmd, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, c->queries, 1);
    if (readback)
        record_readback(c, m);
    VK(vkEndCommandBuffer(c->cmd));
}

static void check_picture(const uint32_t *pixels, unsigned pixel_count, unsigned cubes, bool report) {
    unsigned black = 0, near_dark = 0, near_bright = 0, red = 0, other = 0;
    for (unsigned i = 0; i < pixel_count; ++i) {
        uint32_t pixel = pixels[i];
        if (pixel == 0xff000000) ++black;
        else if (pixel == dark) ++near_dark;
        else if (pixel == bright) ++near_bright;
        else if (pixel == occluded) ++red;
        else ++other;
    }
    bool correct = black > pixel_count / 8 && near_dark > cubes * 1000 && near_bright > cubes * 1000 &&
        !red && !other;
    if (report || !correct)
        printf("pixels black=%u dark=%u bright=%u occluded=%u other=%u correct=%d\n",
            black, near_dark, near_bright, red, other, correct);
    if (!correct)
        fail("offscreen pixel validation failed");
}

static uint64_t picture_hash(const uint32_t *pixels, unsigned pixel_count) {
    uint64_t hash = UINT64_C(14695981039346656037);
    for (unsigned index = 0; index < pixel_count; ++index) {
        hash ^= pixels[index];
        hash *= UINT64_C(1099511628211);
    }
    return hash;
}

static int compare(const void *left, const void *right) {
    double a = *(const double *)left, b = *(const double *)right;
    return (a > b) - (a < b);
}

static void report(const char *stage, double *data, unsigned count) {
    qsort(data, count, sizeof(*data), compare);
    printf(" %s_n=%u %s_p50_us=%.1f %s_p95_us=%.1f", stage, count, stage,
        (data[count / 2] + data[(count - 1) / 2]) / 2, stage, data[(95 * count + 99) / 100 - 1]);
}

static double gpu_time_us(const Context *c) {
    uint64_t timestamps[2];
    VK(vkGetQueryPoolResults(c->device, c->queries, 0, 2, sizeof(timestamps), timestamps,
        sizeof(uint64_t), VK_QUERY_RESULT_64_BIT | VK_QUERY_RESULT_WAIT_BIT));
    uint64_t mask = c->timestamp_bits < 64 ? (UINT64_C(1) << c->timestamp_bits) - 1 : UINT64_MAX;
    return (double)((timestamps[1] - timestamps[0]) & mask) * c->props.limits.timestampPeriod / 1000.0;
}

static void run(const Context *c, const Context *readback_context, const Mesh *m, unsigned cubes,
    unsigned rounds, unsigned seconds, enum mesh_profile profile, enum command_recording recording) {
    unsigned pixel_count = c->extent.width * c->extent.height;
    uint32_t *reference = alloc_array(pixel_count, sizeof(*reference));
    uint32_t *staging = m->stage_readback ? alloc_array(pixel_count, sizeof(*staging)) : NULL;
    size_t pixel_bytes = pixel_count * sizeof(*reference);
    double en[WINDOW], co[WINDOW], wa[WINDOW], total[WINDOW], gpu[WINDOW];
    unsigned count = 0, window = 0, frames = 0;
    uint64_t start = 0, window_start = 0;
    struct mesh_wall_time wall = {0};
    struct mesh_frame_time breakdown = {0};
    VkCommandBufferUsageFlags flags = recording == COMMAND_DEFAULT ? VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT : 0;
    if (recording == COMMAND_REUSE)
        encode(c, m, cubes, rounds, false, flags);
    for (unsigned frame = 0;; ++frame) {
        bool validate = frame == 0 || (frame >= WARMUP && count + 1 == WINDOW);
        const bool sample_cpu = profile != MESH_PROFILE_NONE && frame >= WARMUP && (frame - WARMUP) % 16 == 0;
        const uint64_t cpu_start = sample_cpu ? mesh_thread_ns() : 0;
        uint64_t begin_ns = now_ns();
        if (frame == WARMUP)
            start = window_start = begin_ns;
        if (recording != COMMAND_REUSE)
            encode(c, m, cubes, rounds, validate && profile == MESH_PROFILE_NONE, flags);
        const uint64_t cpu_end = cpu_start ? mesh_thread_ns() : 0;
        uint64_t recorded = now_ns();
        uint64_t queued = submit(c);
        uint64_t end = now_ns();
        bool done = frame >= WARMUP && end - start >= seconds * UINT64_C(1000000000);
        double gpu_elapsed = frame >= WARMUP && c->queries ? gpu_time_us(c) : 0;
        uint64_t query_end = c->queries && profile != MESH_PROFILE_NONE && frame >= WARMUP ? now_ns() : end;
        uint64_t readback_end = query_end;
        uint64_t iteration_end = end;
        if (profile != MESH_PROFILE_NONE) {
            if (validate || done) {
                /* Keep the readback submission outside the timed render. */
                begin(readback_context);
                record_readback(readback_context, m);
                VK(vkEndCommandBuffer(readback_context->cmd));
                submit(readback_context);
                readback_end = now_ns();
            }
        } else if (done && !validate) {
            encode(c, m, cubes, rounds, true, flags);
            submit(c);
        }
        if (validate || done) {
            const uint32_t *pixels = m->readback.data;
            if (staging) {
                /* Read a write-combined mapping once, then inspect CPU memory. */
                memcpy(staging, pixels, pixel_bytes);
                pixels = staging;
                readback_end = now_ns();
            }
            check_picture(pixels, pixel_count, cubes, frame == 0);
            if (frame == 0) {
                memcpy(reference, pixels, pixel_bytes);
                if (profile != MESH_PROFILE_NONE)
                    report_mesh_pixels(pixels, c->extent.width, c->extent.height, 2 * cubes * rounds);
                if (recording != COMMAND_DEFAULT)
                    printf("MESH_VK_PIXELS draws=%u hash=%016" PRIx64 "\n",
                        2 * cubes * rounds, picture_hash(pixels, pixel_count));
            } else if (memcmp(reference, pixels, pixel_bytes)) {
                fail("offscreen frame differs from first frame");
            }
            if (profile != MESH_PROFILE_NONE)
                iteration_end = now_ns();
        } else if (profile != MESH_PROFILE_NONE) {
            iteration_end = query_end;
        }
        if (frame < WARMUP)
            continue;
        if (profile != MESH_PROFILE_NONE) {
            wall.render_ns += end - begin_ns;
            wall.query_ns += query_end - end;
            wall.readback_ns += readback_end - query_end;
            wall.verify_ns += iteration_end - readback_end;
            wall.checks += validate || done;
            record_mesh_frame(&breakdown, begin_ns, recorded, queued, end, gpu_elapsed, cpu_start, cpu_end);
        }
        en[count] = (recorded - begin_ns) / 1000.0;
        co[count] = (queued - recorded) / 1000.0;
        wa[count] = (end - queued) / 1000.0;
        total[count] = co[count] + wa[count];
        if (c->queries)
            gpu[count] = gpu_elapsed;
        ++count;
        ++frames;
        if (count == WINDOW || done) {
            printf("MESH_WINDOW draws=%u window=%u frames=%u seconds=%.3f", 2 * cubes * rounds, ++window, count,
                (iteration_end - window_start) / 1000000000.0);
            report("encode", en, count);
            report("commit", co, count);
            report("wait", wa, count);
            report("total", total, count);
            if (c->queries) {
                unsigned gpu_count = 0;
                for (unsigned i = 0; i < count; ++i)
                    if (gpu[i] > 0)
                        gpu[gpu_count++] = gpu[i];
                if (gpu_count)
                    report("gpu", gpu, gpu_count);
            }
            putchar('\n');
            if (profile != MESH_PROFILE_NONE) {
                report_mesh_wall_time(&wall, 2 * cubes * rounds, window, count,
                    iteration_end - window_start, c->queries != VK_NULL_HANDLE);
                report_mesh_frame_time(&breakdown, 2 * cubes * rounds, window, count);
                wall = (struct mesh_wall_time){0};
                breakdown = (struct mesh_frame_time){0};
            }
            window_start = iteration_end;
            count = 0;
        }
        if (done) {
            printf("MESH_VK_SUMMARY draws=%u frames=%u fps=%.3f\n", 2 * cubes * rounds, frames,
                frames * 1000000000.0 / (iteration_end - start));
            break;
        }
    }
    if (profile == MESH_PROFILE_NONE) {
        encode(c, m, cubes, rounds, true, flags);
        submit(c);
        check_picture(m->readback.data, pixel_count, cubes, false);
        if (memcmp(reference, m->readback.data, pixel_bytes))
            fail("final offscreen frame differs from first frame");
    }
    free(staging);
    free(reference);
}

static int benchmark_copy(Context *c) {
    printf("GPU_COPY_DEVICE backend=vulkan name=%s\n", c->props.deviceName);
    for (unsigned size = 0; size < sizeof(copy_sizes) / sizeof(copy_sizes[0]); ++size) {
        const size_t bytes = copy_sizes[size];
        Buffer source = make_buffer(c, bytes, VK_BUFFER_USAGE_TRANSFER_SRC_BIT);
        Buffer target = make_buffer(c, bytes, VK_BUFFER_USAGE_TRANSFER_DST_BIT);
        seed_copy(source.data, bytes);
        memset(target.data, 0, bytes);
        for (unsigned sample = 0; sample < COPY_WARMUP + COPY_SAMPLES; ++sample) {
            stamp_copy(source.data, bytes, sample);
            begin(c);
            if (c->queries) {
                vkCmdResetQueryPool(c->cmd, c->queries, 0, 2);
                vkCmdWriteTimestamp(c->cmd, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, c->queries, 0);
            }
            VkBufferCopy range = {.size = bytes};
            vkCmdCopyBuffer(c->cmd, source.buffer, target.buffer, 1, &range);
            if (c->queries)
                vkCmdWriteTimestamp(c->cmd, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, c->queries, 1);
            VkBufferMemoryBarrier host = {VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER,
                .srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT, .dstAccessMask = VK_ACCESS_HOST_READ_BIT,
                .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED, .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .buffer = target.buffer, .size = bytes};
            vkCmdPipelineBarrier(c->cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT,
                0, 0, NULL, 1, &host, 0, NULL);
            VK(vkEndCommandBuffer(c->cmd));
            uint64_t start = now_ns();
            submit(c);
            uint64_t end = now_ns();
            if (!check_copy(source.data, target.data, bytes, sample))
                return 2;
            if (sample >= COPY_WARMUP)
                printf("GPU_COPY_SAMPLE bytes=%zu index=%u wall_us=%.3f gpu_us=%.3f\n",
                       bytes, sample - COPY_WARMUP, (end - start) / 1000.0, c->queries ? gpu_time_us(c) : 0);
        }
        destroy_buffer(c, target);
        destroy_buffer(c, source);
    }
    puts("GPU_COPY_PASS");
    return 0;
}

static int benchmark_compute(Context *c) {
    size_t bytes = MIX_WORDS * sizeof(uint32_t);
    Buffer source = make_buffer(c, bytes, VK_BUFFER_USAGE_STORAGE_BUFFER_BIT);
    Buffer target = make_buffer(c, bytes, VK_BUFFER_USAGE_STORAGE_BUFFER_BIT);
    Buffer config = make_buffer(c, sizeof(uint32_t), VK_BUFFER_USAGE_STORAGE_BUFFER_BIT);
    VkDescriptorSetLayoutBinding bindings[3] = {0};
    for (unsigned i = 0; i < 3; ++i) {
        bindings[i] = (VkDescriptorSetLayoutBinding){i, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1,
            VK_SHADER_STAGE_COMPUTE_BIT, NULL};
    }
    VkDescriptorSetLayoutCreateInfo set_info = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
        .bindingCount = 3, .pBindings = bindings};
    VkDescriptorSetLayout set_layout;
    VK(vkCreateDescriptorSetLayout(c->device, &set_info, NULL, &set_layout));
    VkDescriptorPoolSize pool_size = {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 3};
    VkDescriptorPoolCreateInfo pool_info = {VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
        .maxSets = 1, .poolSizeCount = 1, .pPoolSizes = &pool_size};
    VkDescriptorPool pool;
    VK(vkCreateDescriptorPool(c->device, &pool_info, NULL, &pool));
    VkDescriptorSetAllocateInfo set_alloc = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
        .descriptorPool = pool, .descriptorSetCount = 1, .pSetLayouts = &set_layout};
    VkDescriptorSet set;
    VK(vkAllocateDescriptorSets(c->device, &set_alloc, &set));
    VkDescriptorBufferInfo buffers[] = {{source.buffer, 0, bytes}, {target.buffer, 0, bytes},
        {config.buffer, 0, sizeof(uint32_t)}};
    VkWriteDescriptorSet writes[3];
    for (unsigned i = 0; i < 3; ++i) {
        writes[i] = (VkWriteDescriptorSet){VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = set,
            .dstBinding = i, .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
            .pBufferInfo = &buffers[i]};
    }
    vkUpdateDescriptorSets(c->device, 3, writes, 0, NULL);
    VkPipelineLayoutCreateInfo layout_info = {VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
        .setLayoutCount = 1, .pSetLayouts = &set_layout};
    VkPipelineLayout layout;
    VK(vkCreatePipelineLayout(c->device, &layout_info, NULL, &layout));
#if defined(__APPLE__)
    VkShaderModule module = shader(c, "/redwood/share/gpu-mix.spv");
#else
    VkShaderModule module = shader(c, "gpu-mix.spv");
#endif
    VkComputePipelineCreateInfo pipeline_info = {VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
        .stage = {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_COMPUTE_BIT,
            .module = module, .pName = "main"}, .layout = layout};
    VkPipeline pipeline;
    uint64_t start = now_ns();
    VK(vkCreateComputePipelines(c->device, VK_NULL_HANDLE, 1, &pipeline_info, NULL, &pipeline));
    printf("GPU_COMPUTE_DEVICE backend=vulkan name=%s pipeline_us=%.3f\n", c->props.deviceName, (now_ns() - start) / 1000.0);
    vkDestroyShaderModule(c->device, module, NULL);
    seed_copy(source.data, bytes);
    memset(target.data, 0, bytes);
    for (unsigned run = 0; run < sizeof(mix_rounds) / sizeof(mix_rounds[0]); ++run) {
        unsigned rounds = mix_rounds[run];
        *(uint32_t *)config.data = rounds;
        for (unsigned sample = 0; sample < COPY_WARMUP + COPY_SAMPLES; ++sample) {
            stamp_copy(source.data, bytes, sample);
            begin(c);
            if (c->queries) {
                vkCmdResetQueryPool(c->cmd, c->queries, 0, 2);
                vkCmdWriteTimestamp(c->cmd, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, c->queries, 0);
            }
            vkCmdBindPipeline(c->cmd, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
            vkCmdBindDescriptorSets(c->cmd, VK_PIPELINE_BIND_POINT_COMPUTE, layout, 0, 1, &set, 0, NULL);
            vkCmdDispatch(c->cmd, MIX_WORDS / MIX_LOCAL_SIZE, 1, 1);
            if (c->queries)
                vkCmdWriteTimestamp(c->cmd, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, c->queries, 1);
            VkBufferMemoryBarrier host = {VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER,
                .srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT, .dstAccessMask = VK_ACCESS_HOST_READ_BIT,
                .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED, .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                .buffer = target.buffer, .size = bytes};
            vkCmdPipelineBarrier(c->cmd, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_HOST_BIT,
                0, 0, NULL, 1, &host, 0, NULL);
            VK(vkEndCommandBuffer(c->cmd));
            start = now_ns();
            submit(c);
            uint64_t end = now_ns();
            if (!check_mix(source.data, target.data, rounds, sample))
                return 2;
            if (sample >= COPY_WARMUP)
                printf("GPU_COMPUTE_SAMPLE rounds=%u index=%u wall_us=%.3f gpu_us=%.3f\n",
                       rounds, sample - COPY_WARMUP, (end - start) / 1000.0, c->queries ? gpu_time_us(c) : 0);
        }
    }
    vkDestroyPipeline(c->device, pipeline, NULL);
    vkDestroyPipelineLayout(c->device, layout, NULL);
    vkDestroyDescriptorPool(c->device, pool, NULL);
    vkDestroyDescriptorSetLayout(c->device, set_layout, NULL);
    destroy_buffer(c, config);
    destroy_buffer(c, target);
    destroy_buffer(c, source);
    puts("GPU_COMPUTE_PASS");
    return 0;
}

int main(int argc, char **argv) {
    bool copy = argc == 2 && strcmp(argv[1], "--gpu-copy") == 0;
    bool compute = argc == 2 && strcmp(argv[1], "--gpu-compute") == 0;
    if (copy || compute) {
        Context context = make_context(true);
        int result = copy ? benchmark_copy(&context) : benchmark_compute(&context);
        if (context.queries)
            vkDestroyQueryPool(context.device, context.queries, NULL);
        vkDestroyFence(context.device, context.fence, NULL);
        vkDestroyCommandPool(context.device, context.pool, NULL);
        vkDestroyDevice(context.device, NULL);
        vkDestroyInstance(context.instance, NULL);
        return result;
    }
    enum mesh_profile profile = MESH_PROFILE_NONE;
    bool cached_readback = false;
    enum command_recording recording = COMMAND_DEFAULT;
    if (argc == 5 && !strcmp(argv[3], "--1440p")) {
        if (!strcmp(argv[4], "--mesh-profile-rerecord"))
            recording = COMMAND_RERECORD;
        else if (!strcmp(argv[4], "--mesh-profile-reuse"))
            recording = COMMAND_REUSE;
        cached_readback = recording != COMMAND_DEFAULT || !strcmp(argv[4], "--mesh-profile-cached-readback");
        if (!strcmp(argv[4], "--mesh-profile"))
            profile = MESH_PROFILE_TIMESTAMPS;
        else if (cached_readback || !strcmp(argv[4], "--mesh-profile-no-timestamps"))
            profile = MESH_PROFILE_NO_TIMESTAMPS;
        if (profile != MESH_PROFILE_NONE)
            --argc;
    }
    if (argc != 3 && (argc != 4 || strcmp(argv[3], "--1440p")))
        fail("usage: mesh-vulkan ROUNDS SECONDS_PER_LOAD [--1440p [--mesh-profile | "
             "--mesh-profile-no-timestamps | --mesh-profile-cached-readback | "
             "--mesh-profile-rerecord | --mesh-profile-reuse]]");
    setvbuf(stdout, NULL, _IOLBF, 0);
    unsigned rounds = argument(argv[1], 16), seconds = argument(argv[2], 180);
    Context c = make_context(profile != MESH_PROFILE_NO_TIMESTAMPS);
    c.extent = argc == 4 ? (VkExtent2D){2 * WIDTH, 2 * HEIGHT} : (VkExtent2D){WIDTH, HEIGHT};
    Context readback_context = c;
    if (recording != COMMAND_DEFAULT) {
        /* Same submission and fence policy as the control. Reading pixels must
         * never reset the reusable render command buffer. */
        VkCommandBufferAllocateInfo info = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
            .commandPool = c.pool, .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY, .commandBufferCount = 1};
        VK(vkAllocateCommandBuffers(c.device, &info, &readback_context.cmd));
        printf("MESH_VK_RECORDING mode=%s\n", recording == COMMAND_REUSE ? "reuse" : "rerecord");
    }
    printf("MESH_VK_DEVICE name=%s vendor=0x%x driver=0x%x api=%u.%u timestamp_bits=%u\n", c.props.deviceName,
        c.props.vendorID, c.props.driverVersion, VK_API_VERSION_MAJOR(c.props.apiVersion),
        VK_API_VERSION_MINOR(c.props.apiVersion), c.timestamp_bits);
    printf("dada-vulkan-mesh: %ux%u, %u/%u draws, indexed + texture fetch + depth\n", c.extent.width, c.extent.height, 8 * rounds, 32 * rounds);
    Mesh mesh = make_scene(&c, cached_readback, profile != MESH_PROFILE_NONE);
    run(&c, &readback_context, &mesh, 4, rounds, seconds, profile, recording);
    run(&c, &readback_context, &mesh, CUBES, rounds, seconds, profile, recording);
    puts("PASS: indexed textured depth mesh");
    vkDestroyPipeline(c.device, mesh.pipeline, NULL);
    vkDestroyPipelineLayout(c.device, mesh.layout, NULL);
    vkDestroyDescriptorPool(c.device, mesh.descriptors, NULL);
    vkDestroyDescriptorSetLayout(c.device, mesh.set_layout, NULL);
    vkDestroySampler(c.device, mesh.sampler, NULL);
    vkDestroyFramebuffer(c.device, mesh.framebuffer, NULL);
    vkDestroyRenderPass(c.device, mesh.pass, NULL);
    for (unsigned i = 0; i < 2; ++i)
        destroy_image(&c, mesh.patterns[i]);
    destroy_image(&c, mesh.depth);
    destroy_image(&c, mesh.color);
    destroy_buffer(&c, mesh.readback);
    destroy_buffer(&c, mesh.index);
    destroy_buffer(&c, mesh.vertices);
    if (c.queries)
        vkDestroyQueryPool(c.device, c.queries, NULL);
    vkDestroyFence(c.device, c.fence, NULL);
    vkDestroyCommandPool(c.device, c.pool, NULL);
    vkDestroyDevice(c.device, NULL);
    vkDestroyInstance(c.instance, NULL);
    return 0;
}
