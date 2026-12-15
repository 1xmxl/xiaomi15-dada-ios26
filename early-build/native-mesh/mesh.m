#include "gpu-mix.h"
#include "mesh_wall_time.h"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>
#import <dispatch/dispatch.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#import "scene.h"
#ifdef MESH_HEAVY_TRIAL
#import "stress_scene.h"
#endif

enum { WARMUP = 4, TIMED_FRAMES = 20 };
enum mesh_trial {
    MESH_TRIAL_NONE,
    MESH_TRIAL_SHARED,
    MESH_TRIAL_PRIVATE,
    MESH_TRIAL_OFFSET,
    MESH_TRIAL_DISCARD_DEPTH,
};

static BOOL mesh_readback(id<MTLCommandQueue> queue, id<MTLTexture> target,
                          id<MTLBuffer> result, unsigned width, unsigned height)
{
    const NSUInteger row = width * sizeof(uint32_t);
    id<MTLCommandBuffer> buffer = [queue commandBuffer];
    id<MTLBlitCommandEncoder> encoder = [buffer blitCommandEncoder];
    if (!encoder || !result.contents)
        return NO;
    [encoder copyFromTexture:target sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0,0,0)
                  sourceSize:MTLSizeMake(width,height,1) toBuffer:result destinationOffset:0
         destinationBytesPerRow:row destinationBytesPerImage:row * height];
    [encoder endEncoding];
    [buffer commit];
    [buffer waitUntilCompleted];
    return buffer.status == MTLCommandBufferStatusCompleted && !buffer.error;
}

static BOOL check_picture(const uint32_t *pixels, unsigned pixel_count, unsigned cubes, unsigned frame)
{
    unsigned counts[4] = {0};  // black, dark, bright, far-layer red
    unsigned other = 0;
    for (unsigned i = 0; i < pixel_count; i++) {
        switch (pixels[i]) {
        case 0xff000000: counts[0]++; break;
        case 0xff1858b0: counts[1]++; break;
        case 0xffb0d830: counts[2]++; break;
        case 0xff151ce8: counts[3]++; break;
        default: other++; break;
        }
    }
    BOOL correct = counts[0] > pixel_count / 8 && counts[1] > cubes * 1000 &&
        counts[2] > cubes * 1000 && counts[3] == 0 && other == 0;
    if (frame == 0 || !correct)
        printf("pixels black=%u dark=%u bright=%u occluded=%u other=%u correct=%d\n",
            counts[0], counts[1], counts[2], counts[3], other, correct);
    return correct;
}

struct mesh_timing {
    double encode, commit, wait, gpu;
};

static int compare_times(const void *left, const void *right)
{
    double a = *(const double *)left, b = *(const double *)right;
    return (a > b) - (a < b);
}

static void report_stage(const char *stage, double *times, unsigned count)
{
    if (count == 0)
        return;
    qsort(times, count, sizeof(*times), compare_times);
    unsigned p95 = (95 * count + 99) / 100 - 1;
    double p50 = (times[count / 2] + times[(count - 1) / 2]) / 2;
    printf(" %s_n=%u %s_p50_us=%.1f %s_p95_us=%.1f", stage, count, stage, p50, stage, times[p95]);
}

static void report_window(const struct mesh_timing *samples, unsigned count, unsigned draws,
                          unsigned window, double seconds)
{
    enum { WINDOW_FRAMES = 120 };
    double encode[WINDOW_FRAMES], commit[WINDOW_FRAMES], wait[WINDOW_FRAMES];
    double total[WINDOW_FRAMES], gpu[WINDOW_FRAMES];
    unsigned gpu_count = 0;
    for (unsigned i = 0; i < count; i++) {
        encode[i] = samples[i].encode;
        commit[i] = samples[i].commit;
        wait[i] = samples[i].wait;
        total[i] = samples[i].commit + samples[i].wait;
        if (samples[i].gpu > 0)
            gpu[gpu_count++] = samples[i].gpu;
    }
    printf("MESH_WINDOW draws=%u window=%u frames=%u seconds=%.3f", draws, window, count, seconds);
    report_stage("encode", encode, count);
    report_stage("commit", commit, count);
    report_stage("wait", wait, count);
    report_stage("total", total, count);
    report_stage("gpu", gpu, gpu_count);
    putchar('\n');
}

static int benchmark(id<MTLDevice> device, id<MTLLibrary> library, unsigned rounds, unsigned seconds,
                     unsigned width, unsigned height, CAMetalLayer *layer, enum mesh_profile profile,
                     enum mesh_trial trial)
{
    NSError *error = nil;
    uint64_t pipeline_start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
    id<MTLRenderPipelineState> pipeline = make_pipeline(device, library, &error, NO);
    printf("MESH_METAL_PIPELINE create_us=%.1f\n",
           (clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - pipeline_start) / 1000.0);
    if (!pipeline) {
        printf("failed: pipeline %s\n", [[error description] UTF8String] ?: "no error detail");
        return 2;
    }
    MTLDepthStencilDescriptor *depthDesc = [MTLDepthStencilDescriptor new];
    depthDesc.depthCompareFunction = MTLCompareFunctionLess;
    depthDesc.depthWriteEnabled = YES;
    id<MTLDepthStencilState> depthState = [device newDepthStencilStateWithDescriptor:depthDesc];

    struct vertex mesh[2][CUBES][VERTICES];
    make_mesh(mesh);
    id<MTLBuffer> vertices = [device newBufferWithBytes:mesh length:sizeof(mesh)
        options:MTLResourceStorageModeShared];
    id<MTLBuffer> index = [device newBufferWithBytes:indices length:sizeof(indices)
        options:MTLResourceStorageModeShared];
    id<MTLTexture> color;
    if (trial == MESH_TRIAL_NONE) {
        color = make_texture(device, MTLPixelFormatBGRA8Unorm, width, height, MTLTextureUsageRenderTarget);
    } else {
        MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
            width:width height:height mipmapped:NO];
        desc.usage = MTLTextureUsageRenderTarget;
        desc.storageMode = trial == MESH_TRIAL_PRIVATE ? MTLStorageModePrivate : MTLStorageModeShared;
        color = [device newTextureWithDescriptor:desc];
    }
    id<MTLTexture> depth = make_texture(device, MTLPixelFormatDepth32Float,
        width, height, MTLTextureUsageRenderTarget);
    id<MTLTexture> patterns[] = {make_pattern(device, NO, 0), make_pattern(device, YES, 0)};
    id<MTLCommandQueue> queue = [device newCommandQueue];
    if (!depthState || !vertices || !index || !color || !depth || !patterns[0] ||
        !patterns[1] || !queue) {
        printf("failed: depthState=%d vertices=%d index=%d color=%d depth=%d textures=%d queue=%d\n",
            depthState != nil, vertices != nil, index != nil, color != nil, depth != nil,
            patterns[0] != nil && patterns[1] != nil, queue != nil);
        return 2;
    }
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.colorAttachments[0].texture = color;
    pass.colorAttachments[0].loadAction = MTLLoadActionClear;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    pass.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 1);
    pass.depthAttachment.texture = depth;
    pass.depthAttachment.loadAction = MTLLoadActionClear;
    // In the discard trial this depth texture is cleared on the next pass.
    // Readback only consumes color.
    pass.depthAttachment.storeAction = trial == MESH_TRIAL_DISCARD_DEPTH
        ? MTLStoreActionDontCare : MTLStoreActionStore;
    pass.depthAttachment.clearDepth = 1;

    unsigned pixel_count = width * height;
    size_t byteCount = pixel_count * sizeof(uint32_t);
    NSMutableData *pixels = [NSMutableData dataWithLength:byteCount];
    NSMutableData *reference = [NSMutableData dataWithLength:byteCount];
    id<MTLBuffer> staging = trial == MESH_TRIAL_NONE ? nil :
        [device newBufferWithLength:byteCount options:MTLResourceStorageModeShared | MTLResourceCPUCacheModeDefaultCache];
    if (trial != MESH_TRIAL_NONE) {
        const MTLStorageMode expected = trial == MESH_TRIAL_PRIVATE ? MTLStorageModePrivate : MTLStorageModeShared;
        if (!staging.contents || color.storageMode != expected) {
            puts("MESH_TARGET_FAIL storage mode or staging allocation");
            return 2;
        }
        printf("MESH_TARGET mode=%s bind=%s readback=blit bytes=%zu depth=%s\n",
               expected == MTLStorageModePrivate ? "private" : "shared",
               trial == MESH_TRIAL_OFFSET ? "offset" : "rebind", byteCount,
               trial == MESH_TRIAL_DISCARD_DEPTH ? "discard" : "store");
    }
    for (unsigned cubes = 4; cubes <= CUBES; cubes *= 4) {
        struct mesh_timing samples[120];
        unsigned count = 0, window = 0;
        uint64_t measured = 0, window_start = 0;
        struct mesh_wall_time wall = {0};
        struct mesh_frame_time breakdown = {0};
        for (unsigned frame = 0;; frame++) {
            @autoreleasepool {
                id<CAMetalDrawable> drawable = layer ? [layer nextDrawable] : nil;
                if (layer && (!drawable.texture || drawable.texture.width != width || drawable.texture.height != height)) {
                    puts("MESH_DRAWABLE_FAIL texture unavailable or wrong size");
                    return 2;
                }
                id<MTLTexture> target = layer ? drawable.texture : color;
                if (drawable)
                    pass.colorAttachments[0].texture = target;
                const BOOL sample_cpu = profile != MESH_PROFILE_NONE && frame >= WARMUP
                    && (frame - WARMUP) % 16 == 0;
                const uint64_t cpu_start = sample_cpu ? mesh_thread_ns() : 0;
                uint64_t encode_start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                if (frame == WARMUP)
                    window_start = measured = encode_start;
                id<MTLCommandBuffer> commands = [queue commandBuffer];
                id<MTLRenderCommandEncoder> encoder = [commands renderCommandEncoderWithDescriptor:pass];
                if (!encoder) {
                    puts("failed: command buffer or render encoder");
                    return 2;
                }
                encode_mesh_with_binding(encoder, pipeline, depthState, vertices, index,
                    patterns[0], patterns[1], cubes, rounds, trial == MESH_TRIAL_OFFSET);
                [encoder endEncoding];
                const uint64_t cpu_end = cpu_start ? mesh_thread_ns() : 0;
                uint64_t start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                [commands commit];
                uint64_t submitted = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                [commands waitUntilCompleted];
                uint64_t end = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                if ([commands status] != MTLCommandBufferStatusCompleted || [commands error]) {
                    printf("failed: frame=%u draws=%u status=%lu error=%s\n", frame, cubes * 2,
                        (unsigned long)[commands status], [[[commands error] description] UTF8String] ?: "none");
                    return 2;
                }
                BOOL done = seconds ? (measured && end - measured >= seconds * 1000000000ULL)
                    : frame + 1 == WARMUP + TIMED_FRAMES;
                BOOL validate = !seconds || frame == 0 || done || (frame >= WARMUP && count + 1 == 120);
                double gpu_start = 0, gpu_end = 0;
                if (profile != MESH_PROFILE_NO_TIMESTAMPS && profile != MESH_PROFILE_NONE && frame >= WARMUP) {
                    gpu_start = commands.GPUStartTime;
                    gpu_end = commands.GPUEndTime;
                }
                uint64_t query_end = profile == MESH_PROFILE_TIMESTAMPS && frame >= WARMUP
                    ? clock_gettime_nsec_np(CLOCK_UPTIME_RAW) : end;
                uint64_t readback_end = query_end;
                uint64_t iteration_end = query_end;
                if (validate) {
                    const void *picture;
                    if (staging) {
                        if (!mesh_readback(queue, target, staging, width, height)) {
                            puts("MESH_TARGET_FAIL blit readback");
                            return 2;
                        }
                        picture = staging.contents;
                    } else {
                        [target getBytes:[pixels mutableBytes] bytesPerRow:width * sizeof(uint32_t)
                            fromRegion:MTLRegionMake2D(0, 0, width, height) mipmapLevel:0];
                        picture = pixels.bytes;
                    }
                    if (profile != MESH_PROFILE_NONE)
                        readback_end = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                    if (frame == 0)
                        memcpy([reference mutableBytes], picture, byteCount);
                    if (!check_picture(picture, pixel_count, cubes, frame) ||
                        memcmp([reference bytes], picture, byteCount) != 0) {
                        printf("failed: frame=%u draws=%u output differs\n", frame, cubes * rounds * 2);
                        return 2;
                    }
                    if (profile != MESH_PROFILE_NONE && frame == 0)
                        report_mesh_pixels(picture, width, height, cubes * rounds * 2);
                    if (profile != MESH_PROFILE_NONE)
                        iteration_end = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                }
                if (drawable) {
                    [drawable present];
                    pass.colorAttachments[0].texture = nil;
                }
                if (!seconds)
                    printf("frame=%u draws=%u triangles=%u warmup=%d commit_wait_us=%.1f\n",
                        frame, cubes * rounds * 2, cubes * rounds * 24, frame < WARMUP,
                        (double)(end - start) / 1000.0);
                if (frame >= WARMUP) {
                    if (profile == MESH_PROFILE_NONE) {
                        gpu_start = commands.GPUStartTime;
                        gpu_end = commands.GPUEndTime;
                    } else {
                        wall.render_ns += end - encode_start;
                        wall.query_ns += query_end - end;
                        wall.readback_ns += readback_end - query_end;
                        wall.verify_ns += iteration_end - readback_end;
                        wall.checks += validate;
                        double gpu_us = gpu_start > 0 && gpu_end > gpu_start ? (gpu_end - gpu_start) * 1e6 : 0;
                        record_mesh_frame(&breakdown, encode_start, start, submitted, end, gpu_us, cpu_start, cpu_end);
                    }
                    samples[count++] = (struct mesh_timing){
                        (start - encode_start) / 1000.0, (submitted - start) / 1000.0,
                        (end - submitted) / 1000.0,
                        gpu_start > 0 && gpu_end > gpu_start ? (gpu_end - gpu_start) * 1000000 : 0,
                    };
                    if (count == 120 || done) {
                        report_window(samples, count, cubes * rounds * 2, ++window,
                            (iteration_end - window_start) / 1000000000.0);
                        if (profile != MESH_PROFILE_NONE) {
                            report_mesh_wall_time(&wall, cubes * rounds * 2, window, count,
                                iteration_end - window_start, profile == MESH_PROFILE_TIMESTAMPS);
                            report_mesh_frame_time(&breakdown, cubes * rounds * 2, window, count);
                            wall = (struct mesh_wall_time){0};
                            breakdown = (struct mesh_frame_time){0};
                        }
                        count = 0;
                        window_start = iteration_end;
                    }
                }
                if (done)
                    break;
            }
        }
    }
    puts("PASS: indexed textured depth mesh");
    return 0;
}

#ifdef MESH_HEAVY_TRIAL
static int benchmark_heavy(id<MTLDevice> device, id<MTLLibrary> library, unsigned seconds)
{
    enum { CAPTURE_POSES = 2 };
    const unsigned width = 2560, height = 1440;
    MTLDepthStencilDescriptor *depthDesc = [MTLDepthStencilDescriptor new];
    depthDesc.depthCompareFunction = MTLCompareFunctionLessEqual;
    depthDesc.depthWriteEnabled = YES;
    id<MTLDepthStencilState> depthState = [device newDepthStencilStateWithDescriptor:depthDesc];
    depthDesc.depthCompareFunction = MTLCompareFunctionAlways;
    depthDesc.depthWriteEnabled = NO;
    id<MTLDepthStencilState> blendDepth = [device newDepthStencilStateWithDescriptor:depthDesc];
    NSError *error = nil;
    id<MTLRenderPipelineState> pipeline = make_pipeline(device, library, &error, NO);
    id<MTLRenderPipelineState> blend = make_pipeline(device, library, &error, YES);
    id<MTLCommandQueue> queue = [device newCommandQueue];
    id<MTLTexture> color = make_texture(device, MTLPixelFormatBGRA8Unorm, width, height, MTLTextureUsageRenderTarget);
    id<MTLTexture> depth = make_texture(device, MTLPixelFormatDepth32Float, width, height, MTLTextureUsageRenderTarget);
    id<MTLTexture> patterns[] = {make_pattern(device, NO, 0), make_pattern(device, NO, 1), make_pattern(device, YES, 0)};
    id<MTLBuffer> fullscreen = [device newBufferWithBytes:stress_fullscreen length:sizeof(stress_fullscreen)
                                                  options:MTLResourceStorageModeShared];
    if (!pipeline || !blend || !queue || !depthState || !blendDepth || !color || !depth ||
        !patterns[0] || !patterns[1] || !patterns[2] || !fullscreen) {
        printf("MESH_HEAVY_FAIL resources %s\n", error.description.UTF8String ?: "");
        return 2;
    }
    id<MTLBuffer> vertices[STRESS_MODELS], indices[STRESS_MODELS];
    unsigned triangles = 0;
    const double aspect = (width / (double)STRESS_COLUMNS) / (height / (double)STRESS_ROWS);
    for (unsigned i = 0; i < STRESS_MODELS; i++) {
        const struct stress_geometry *geometry = &stressGeometry[i];
        vertices[i] = make_stress_vertices(device, geometry, aspect);
        indices[i] = [device newBufferWithBytes:geometry->indices length:geometry->index_count * sizeof(uint16_t)
                                       options:MTLResourceStorageModeShared];
        if (!vertices[i] || !indices[i]) {
            puts("MESH_HEAVY_FAIL geometry");
            return 2;
        }
        triangles += (unsigned)(geometry->index_count / 3);
    }
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.colorAttachments[0].texture = color;
    pass.colorAttachments[0].loadAction = MTLLoadActionClear;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    pass.colorAttachments[0].clearColor = MTLClearColorMake(0.02, 0.09, 0.15, 1);
    pass.depthAttachment.texture = depth;
    pass.depthAttachment.loadAction = MTLLoadActionClear;
    pass.depthAttachment.storeAction = MTLStoreActionDontCare;
    pass.depthAttachment.clearDepth = 1;

    const size_t bytes = (size_t)width * height * sizeof(uint32_t);
    NSMutableData *reference[CAPTURE_POSES] = {[NSMutableData dataWithLength:bytes], [NSMutableData dataWithLength:bytes]};
    NSMutableData *pixels = [NSMutableData dataWithLength:bytes];
    if (!reference[0] || !reference[1] || !pixels)
        return 2;
    const unsigned draws = STRESS_COLUMNS * STRESS_ROWS * STRESS_REPETITIONS;
    printf("MESH_HEAVY_SCENE size=%ux%u draws=%u triangles=%u blends=%u seconds=%u\n",
           width, height, draws, triangles * STRESS_ROWS * STRESS_REPETITIONS, STRESS_BLEND_PASSES, seconds);

    struct mesh_timing timings[120];
    uint64_t first = 0, window_start = 0;
    unsigned samples = 0, window = 0, verify = 0;
    for (unsigned frame = 0;; frame++) {
        @autoreleasepool {
            const BOOL readback = frame < CAPTURE_POSES || verify != 0;
            unsigned pose = frame % STRESS_POSES;
            unsigned view = 0;
            if (readback) {
                view = frame < CAPTURE_POSES ? frame : verify - 1;
                pose = view * (STRESS_POSES / 4);
            }
            uint64_t before = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
            if (frame == CAPTURE_POSES)
                first = window_start = before;
            id<MTLCommandBuffer> command = [queue commandBuffer];
            id<MTLRenderCommandEncoder> encoder = [command renderCommandEncoderWithDescriptor:pass];
            if (!encoder) {
                puts("MESH_HEAVY_FAIL encoder");
                return 2;
            }
            encode_stress_scene(encoder, pipeline, depthState, vertices, indices, patterns, width, height, pose);
            encode_stress_blend(encoder, blend, blendDepth, fullscreen, patterns, width, height, pose % 2);
            [encoder endEncoding];
            uint64_t encoded = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
            [command commit];
            uint64_t submitted = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
            [command waitUntilCompleted];
            uint64_t done = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
            if (command.status != MTLCommandBufferStatusCompleted) {
                printf("MESH_HEAVY_FAIL command frame=%u error=%s\n", frame,
                       command.error.localizedDescription.UTF8String ?: "incomplete");
                return 2;
            }
            if (readback) {
                NSMutableData *target = verify ? pixels : reference[view];
                [color getBytes:target.mutableBytes bytesPerRow:width * sizeof(uint32_t)
                    fromRegion:MTLRegionMake2D(0, 0, width, height) mipmapLevel:0];
                if (frame == 1 && memcmp(reference[0].bytes, reference[1].bytes, bytes) == 0) {
                    puts("MESH_HEAVY_FAIL poses produced identical output");
                    return 2;
                }
                if (verify && memcmp(reference[view].bytes, target.bytes, bytes) != 0) {
                    printf("MESH_HEAVY_FAIL pixel replay pose=%u\n", pose);
                    return 2;
                }
                if (verify && ++verify > CAPTURE_POSES)
                    break;
                continue;
            }
            double gpu_start = command.GPUStartTime, gpu_end = command.GPUEndTime;
            timings[samples++] = (struct mesh_timing){(encoded - before) / 1000.0, (submitted - encoded) / 1000.0,
                (done - submitted) / 1000.0, gpu_start > 0 && gpu_end > gpu_start ? (gpu_end - gpu_start) * 1000000 : 0};
            BOOL finished = done - first >= seconds * 1000000000ULL;
            if (samples == 120 || finished) {
                report_window(timings, samples, draws, ++window, (done - window_start) / 1000000000.0);
                samples = 0;
                window_start = done;
            }
            if (finished)
                verify = 1;
        }
    }
    printf("MESH_HEAVY_PASS windows=%u pixel_replays=%u\n", window, CAPTURE_POSES);
    return 0;
}
#endif

static int benchmark_copy(void)
{
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    id<MTLCommandQueue> queue = [device newCommandQueue];
    if (!device || !queue || ![device.name containsString:@"Adreno"]) {
        puts("GPU_COPY_FAIL no Adreno Metal queue");
        return 2;
    }
    printf("GPU_COPY_DEVICE backend=metal name=%s\n", device.name.UTF8String);
    for (unsigned size = 0; size < sizeof(copy_sizes) / sizeof(copy_sizes[0]); ++size) {
        @autoreleasepool {
            const size_t bytes = copy_sizes[size];
            id<MTLBuffer> source = [device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
            id<MTLBuffer> target = [device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
            uint32_t *input = source.contents, *output = target.contents;
            if (!input || !output) {
                printf("GPU_COPY_FAIL allocation bytes=%zu\n", bytes);
                return 2;
            }
            seed_copy(input, bytes);
            memset(output, 0, bytes);
            for (unsigned sample = 0; sample < COPY_WARMUP + COPY_SAMPLES; ++sample) {
                @autoreleasepool {
                    stamp_copy(input, bytes, sample);
                    id<MTLCommandBuffer> commands = [queue commandBuffer];
                    id<MTLBlitCommandEncoder> encoder = [commands blitCommandEncoder];
                    if (!encoder) {
                        puts("GPU_COPY_FAIL blit encoder");
                        return 2;
                    }
                    [encoder copyFromBuffer:source sourceOffset:0 toBuffer:target destinationOffset:0 size:bytes];
                    [encoder endEncoding];
                    uint64_t start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                    [commands commit];
                    [commands waitUntilCompleted];
                    uint64_t end = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                    if (commands.status != MTLCommandBufferStatusCompleted) {
                        printf("GPU_COPY_FAIL command status=%lu error=%s\n", (unsigned long)commands.status,
                               commands.error.localizedDescription.UTF8String ?: "none");
                        return 2;
                    }
                    if (!check_copy(input, output, bytes, sample))
                        return 2;
                    double gpu = commands.GPUStartTime > 0 && commands.GPUEndTime > commands.GPUStartTime
                               ? (commands.GPUEndTime - commands.GPUStartTime) * 1000000.0 : 0;
                    if (sample >= COPY_WARMUP)
                        printf("GPU_COPY_SAMPLE bytes=%zu index=%u wall_us=%.3f gpu_us=%.3f\n",
                               bytes, sample - COPY_WARMUP, (end - start) / 1000.0, gpu);
                }
            }
        }
    }
    puts("GPU_COPY_PASS");
    return 0;
}

static int benchmark_compute(const char *library_path)
{
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    id<MTLCommandQueue> queue = [device newCommandQueue];
    if (!device || !queue || ![device.name containsString:@"Adreno"]) {
        puts("GPU_COMPUTE_FAIL no Adreno Metal queue");
        return 2;
    }
    NSData *bytes = [NSData dataWithContentsOfFile:[NSString stringWithUTF8String:library_path]];
    if (!bytes.length) {
        puts("GPU_COMPUTE_FAIL missing shader file");
        return 2;
    }
    dispatch_data_t data = dispatch_data_create(bytes.bytes, bytes.length, NULL, DISPATCH_DATA_DESTRUCTOR_DEFAULT);
    NSError *error = nil;
    id<MTLLibrary> library = [device newLibraryWithData:data error:&error];
    id<MTLFunction> function = [library newFunctionWithName:@"mixWords"];
    if (!function) {
        printf("GPU_COMPUTE_FAIL library %s\n", error.localizedDescription.UTF8String ?: "no mixWords");
        return 2;
    }
    uint64_t start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
    id<MTLComputePipelineState> pipeline = [device newComputePipelineStateWithFunction:function error:&error];
    uint64_t end = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
    if (!pipeline || pipeline.maxTotalThreadsPerThreadgroup < MIX_LOCAL_SIZE) {
        printf("GPU_COMPUTE_FAIL pipeline %s\n", error.localizedDescription.UTF8String ?: "workgroup unsupported");
        return 2;
    }
    printf("GPU_COMPUTE_DEVICE backend=metal name=%s pipeline_us=%.3f\n", device.name.UTF8String, (end - start) / 1000.0);
    size_t size = MIX_WORDS * sizeof(uint32_t);
    id<MTLBuffer> source = [device newBufferWithLength:size options:MTLResourceStorageModeShared];
    id<MTLBuffer> target = [device newBufferWithLength:size options:MTLResourceStorageModeShared];
    id<MTLBuffer> config = [device newBufferWithLength:sizeof(uint32_t) options:MTLResourceStorageModeShared];
    uint32_t *input = source.contents, *output = target.contents, *rounds_buffer = config.contents;
    if (!input || !output || !rounds_buffer) {
        puts("GPU_COMPUTE_FAIL buffer allocation");
        return 2;
    }
    seed_copy(input, size);
    memset(output, 0, size);
    for (unsigned run = 0; run < sizeof(mix_rounds) / sizeof(mix_rounds[0]); ++run) {
        unsigned rounds = mix_rounds[run];
        *rounds_buffer = rounds;
        for (unsigned sample = 0; sample < COPY_WARMUP + COPY_SAMPLES; ++sample) {
            @autoreleasepool {
                stamp_copy(input, size, sample);
                id<MTLCommandBuffer> cmd = [queue commandBuffer];
                id<MTLComputeCommandEncoder> encoder = [cmd computeCommandEncoder];
                if (!encoder) {
                    puts("GPU_COMPUTE_FAIL missing compute encoder");
                    return 2;
                }
                [encoder setComputePipelineState:pipeline];
                [encoder setBuffer:source offset:0 atIndex:0];
                [encoder setBuffer:target offset:0 atIndex:1];
                [encoder setBuffer:config offset:0 atIndex:2];
                [encoder dispatchThreadgroups:MTLSizeMake(MIX_WORDS / MIX_LOCAL_SIZE, 1, 1)
                        threadsPerThreadgroup:MTLSizeMake(MIX_LOCAL_SIZE, 1, 1)];
                [encoder endEncoding];
                start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                [cmd commit];
                [cmd waitUntilCompleted];
                end = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                if (cmd.status != MTLCommandBufferStatusCompleted) {
                    printf("GPU_COMPUTE_FAIL command %s\n", cmd.error.localizedDescription.UTF8String ?: "incomplete");
                    return 2;
                }
                if (!check_mix(input, output, rounds, sample))
                    return 2;
                double gpu = cmd.GPUStartTime > 0 && cmd.GPUEndTime > cmd.GPUStartTime
                           ? (cmd.GPUEndTime - cmd.GPUStartTime) * 1000000.0 : 0;
                if (sample >= COPY_WARMUP)
                    printf("GPU_COMPUTE_SAMPLE rounds=%u index=%u wall_us=%.3f gpu_us=%.3f\n",
                           rounds, sample - COPY_WARMUP, (end - start) / 1000.0, gpu);
            }
        }
    }
    puts("GPU_COMPUTE_PASS");
    return 0;
}

static BOOL load_probe_picture(id<MTLTexture> texture, NSMutableData *pixels, BOOL reversed,
                               const MTLScissorRect *scissor)
{
    NSUInteger width = texture.width, height = texture.height;
    [texture getBytes:pixels.mutableBytes bytesPerRow:width * sizeof(uint32_t)
        fromRegion:MTLRegionMake2D(0, 0, width, height) mipmapLevel:0];
    const uint32_t *words = pixels.bytes;
    for (NSUInteger y = 0; y < height; y++) {
        for (NSUInteger x = 0; x < width; x++) {
            BOOL invert = reversed;
            if (scissor) {
                invert = x >= scissor->x && x - scissor->x < scissor->width &&
                         y >= scissor->y && y - scissor->y < scissor->height;
            }
            const uint32_t expected = ((((x / 8) ^ (y / 8)) & 1) ^ invert) ? dark : bright;
            if (words[y * width + x] != expected) {
                printf("GPU_LOAD_FAIL pixel=%lu,%lu got=%08x expected=%08x\n",
                       (unsigned long)x, (unsigned long)y, words[y * width + x], expected);
                return NO;
            }
        }
    }
    return YES;
}

static id<MTLCommandBuffer> load_probe_draw(id<MTLCommandQueue> queue,
    MTLRenderPassDescriptor *pass, id<MTLRenderPipelineState> pipeline,
    id<MTLBuffer> vertices, id<MTLTexture> pattern, const MTLScissorRect *scissor)
{
    id<MTLCommandBuffer> commands = [queue commandBuffer];
    id<MTLRenderCommandEncoder> encoder = [commands renderCommandEncoderWithDescriptor:pass];
    if (!encoder)
        return nil;
    [encoder setRenderPipelineState:pipeline];
    [encoder setVertexBuffer:vertices offset:0 atIndex:0];
    [encoder setFragmentTexture:pattern atIndex:0];
    if (scissor)
        [encoder setScissorRects:scissor count:1];
    [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    [encoder endEncoding];
    return commands;
}

static int benchmark_load_action(id<MTLDevice> device, id<MTLLibrary> library)
{
    static const struct vertex triangle[] = {{-1, -1, 0.5f, 1}, {3, -1, 0.5f, 1}, {-1, 3, 0.5f, 1}};
    NSError *error = nil;
    MTLVertexDescriptor *vertexDesc = [MTLVertexDescriptor new];
    vertexDesc.attributes[0].format = MTLVertexFormatFloat4;
    vertexDesc.layouts[0].stride = sizeof(triangle[0]);
    MTLRenderPipelineDescriptor *desc = [MTLRenderPipelineDescriptor new];
    desc.vertexDescriptor = vertexDesc;
    desc.vertexFunction = [library newFunctionWithName:@"meshVertex"];
    desc.fragmentFunction = [library newFunctionWithName:@"meshFragment"];
    desc.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
    id<MTLRenderPipelineState> pipeline = [device newRenderPipelineStateWithDescriptor:desc error:&error];
    id<MTLCommandQueue> queue = [device newCommandQueue];
    id<MTLBuffer> vertices = [device newBufferWithBytes:triangle length:sizeof(triangle)
        options:MTLResourceStorageModeShared];
    id<MTLTexture> patterns[] = {make_pattern(device, NO, 0), make_pattern(device, NO, 1)};
    if (!pipeline || !queue || !vertices || !patterns[0] || !patterns[1]) {
        printf("GPU_LOAD_FAIL setup: %s\n", error.description.UTF8String ?: "resource creation");
        return 2;
    }
    const unsigned widths[] = {WIDTH, 2 * WIDTH}, heights[] = {HEIGHT, 2 * HEIGHT};
    enum { GROUPS = 16, WARMUP_GROUPS = 2 };
    for (unsigned size = 0; size < sizeof(widths) / sizeof(widths[0]); size++) {
        @autoreleasepool {
            const unsigned width = widths[size], height = heights[size];
            id<MTLTexture> target = make_texture(device, MTLPixelFormatBGRA8Unorm,
                width, height, MTLTextureUsageRenderTarget);
            NSMutableData *pixels = [NSMutableData dataWithLength:(size_t)width * height * sizeof(uint32_t)];
            if (!target || !pixels) {
                puts("GPU_LOAD_FAIL attachment-alloc");
                return 2;
            }
            MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
            pass.colorAttachments[0].texture = target;
            pass.colorAttachments[0].storeAction = MTLStoreActionStore;
            for (unsigned group = 0; group < GROUPS + WARMUP_GROUPS; group++) {
                for (unsigned order = 0; order < 4; order++) {
                    @autoreleasepool {
                        const BOOL discard = (order == 1 || order == 2) ^ (group & 1);
                        const BOOL sample = group >= WARMUP_GROUPS;
                        const BOOL check = group == 0 || group + 1 == GROUPS + WARMUP_GROUPS;
                        // Seed separately so GPU and wall timestamps cover the same tested pass only.
                        pass.colorAttachments[0].loadAction = MTLLoadActionDontCare;
                        const BOOL seededReverse = (group & 1) != 0;
                        id<MTLCommandBuffer> seed = load_probe_draw(queue, pass, pipeline, vertices,
                            patterns[seededReverse], NULL);
                        [seed commit];
                        [seed waitUntilCompleted];
                        if (seed.status != MTLCommandBufferStatusCompleted ||
                            (check && !load_probe_picture(target, pixels, seededReverse, NULL))) {
                            puts("GPU_LOAD_FAIL seed");
                            return 2;
                        }

                        pass.colorAttachments[0].loadAction = discard ? MTLLoadActionDontCare : MTLLoadActionLoad;
                        id<MTLCommandBuffer> draw = load_probe_draw(queue, pass, pipeline, vertices,
                            patterns[!seededReverse], NULL);
                        const uint64_t start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                        [draw commit];
                        [draw waitUntilCompleted];
                        const uint64_t end = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
                        if (draw.status != MTLCommandBufferStatusCompleted ||
                            (check && !load_probe_picture(target, pixels, !seededReverse, NULL))) {
                            puts("GPU_LOAD_FAIL draw");
                            return 2;
                        }
                        if (sample) {
                            double gpu = draw.GPUStartTime > 0 && draw.GPUEndTime > draw.GPUStartTime ?
                                (draw.GPUEndTime - draw.GPUStartTime) * 1000000 : 0;
                            printf("GPU_LOAD_SAMPLE width=%u height=%u group=%u order=%u discard=%d wall_us=%.3f gpu_us=%.3f\n",
                                   width, height, group - WARMUP_GROUPS, order, discard, (end - start) / 1000.0, gpu);
                        }
                    }
                }
            }
            pass.colorAttachments[0].loadAction = MTLLoadActionDontCare;
            id<MTLCommandBuffer> seed = load_probe_draw(queue, pass, pipeline, vertices, patterns[0], NULL);
            [seed commit];
            [seed waitUntilCompleted];
            if (seed.status != MTLCommandBufferStatusCompleted || !load_probe_picture(target, pixels, NO, NULL)) {
                puts("GPU_LOAD_FAIL scissor-seed");
                return 2;
            }
            // The unaligned boundary tests that a tile touching the scissor preserves the old pixels outside it.
            const MTLScissorRect scissor = {17, 23, width / 2 + 2, height / 2 - 3};
            pass.colorAttachments[0].loadAction = MTLLoadActionLoad;
            id<MTLCommandBuffer> draw = load_probe_draw(queue, pass, pipeline, vertices, patterns[1], &scissor);
            [draw commit];
            [draw waitUntilCompleted];
            if (draw.status != MTLCommandBufferStatusCompleted || !load_probe_picture(target, pixels, NO, &scissor)) {
                puts("GPU_LOAD_FAIL scissor-preserve");
                return 2;
            }
            printf("GPU_SCISSOR_PASS width=%u height=%u\n", width, height);
        }
    }
    puts("GPU_LOAD_PASS");
    return 0;
}

int main(int argc, char **argv)
{
    @autoreleasepool {
        setvbuf(stdout, NULL, _IOLBF, 0);
        if (argc == 2 && strcmp(argv[1], "--gpu-copy") == 0)
            return benchmark_copy();
        if (argc == 3 && strcmp(argv[1], "--gpu-compute") == 0)
            return benchmark_compute(argv[2]);
        enum mesh_profile profile = MESH_PROFILE_NONE;
        enum mesh_trial trial = MESH_TRIAL_NONE;
        if (argc == 6 && !strcmp(argv[4], "--1440p")) {
            if (!strcmp(argv[5], "--mesh-profile"))
                profile = MESH_PROFILE_TIMESTAMPS;
            else if (!strcmp(argv[5], "--mesh-profile-no-timestamps"))
                profile = MESH_PROFILE_NO_TIMESTAMPS;
            else if (!strcmp(argv[5], "--mesh-target-shared"))
                trial = MESH_TRIAL_SHARED;
            else if (!strcmp(argv[5], "--mesh-target-private"))
                trial = MESH_TRIAL_PRIVATE;
            else if (!strcmp(argv[5], "--mesh-target-offset"))
                trial = MESH_TRIAL_OFFSET;
            else if (!strcmp(argv[5], "--mesh-target-discard-depth"))
                trial = MESH_TRIAL_DISCARD_DEPTH;
            if (trial != MESH_TRIAL_NONE)
                profile = MESH_PROFILE_TIMESTAMPS;
            if (profile != MESH_PROFILE_NONE)
                --argc;
        }
        BOOL drawable_mode = argc == 3 && strcmp(argv[2], "--drawable") == 0;
        BOOL high_resolution = argc == 5 && strcmp(argv[4], "--1440p") == 0;
        BOOL load_probe = argc == 3 && strcmp(argv[2], "--attachment-load") == 0;
        BOOL heavy_probe = NO;
#ifdef MESH_HEAVY_TRIAL
        heavy_probe = argc == 4 && strcmp(argv[2], "--heavy-offscreen") == 0;
#endif
        if (argc != 2 && argc != 4 && !drawable_mode && !high_resolution && !load_probe) {
            fprintf(stderr, "usage: %s mesh.metallib [--drawable | --attachment-load | repetitions seconds-per-load [--1440p [--mesh-profile | --mesh-profile-no-timestamps | --mesh-target-shared | --mesh-target-private | --mesh-target-offset | --mesh-target-discard-depth]]"
#ifdef MESH_HEAVY_TRIAL
                    " | --heavy-offscreen seconds"
#endif
                    "]\n", argv[0]);
            return 2;
        }
        unsigned long rounds = 1, seconds = 0;
        if (argc == 4 || high_resolution) {
            char *tail;
            if (!heavy_probe) {
                rounds = strtoul(argv[2], &tail, 10);
                if (!*argv[2] || *tail || rounds < 1 || rounds > 16)
                    return 2;
            }
            seconds = strtoul(argv[3], &tail, 10);
            if (!*argv[3] || *tail || seconds < 1 || seconds > 180)
                return 2;
        }
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device || ![device.name containsString:@"Adreno"]) {
            puts("failed: no Adreno Metal device");
            return 2;
        }
        printf("METAL_MESH_DEVICE %s\n", device.name.UTF8String);
        NSData *bytes = [NSData dataWithContentsOfFile:[NSString stringWithUTF8String:argv[1]]];
        if (!bytes.length) {
            puts("failed: shader file");
            return 2;
        }
        dispatch_data_t data = dispatch_data_create([bytes bytes], [bytes length], NULL,
            DISPATCH_DATA_DESTRUCTOR_DEFAULT);
        NSError *error = nil;
        id<MTLLibrary> library = [device newLibraryWithData:data error:&error];
        if (!library) {
            printf("failed: library %s\n", [[error description] UTF8String] ?: "no error detail");
            return 2;
        }
        if (load_probe)
            return benchmark_load_action(device, library);
#ifdef MESH_HEAVY_TRIAL
        if (heavy_probe)
            return benchmark_heavy(device, library, (unsigned)seconds);
#endif
        unsigned width = high_resolution ? 2 * WIDTH : WIDTH;
        unsigned height = high_resolution ? 2 * HEIGHT : HEIGHT;
        printf("dada-metal-mesh: %ux%u, %lu/%lu draws, indexed + texture fetch + depth\n",
            width, height, 8 * rounds, 32 * rounds);
        CAMetalLayer *layer = nil;
        if (drawable_mode) {
            layer = [CAMetalLayer layer];
            layer.device = device;
            layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
            layer.drawableSize = CGSizeMake(WIDTH, HEIGHT);
            layer.framebufferOnly = NO;
            puts("MESH_DRAWABLE_BEGIN 720p, no window");
        }
        int result = benchmark(device, library, (unsigned)rounds, (unsigned)seconds, width, height, layer, profile, trial);
        if (drawable_mode)
            printf("MESH_DRAWABLE_END result=%d\n", result);
        return result;
    }
}
