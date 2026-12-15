// Timed, offscreen Metal replay of the Khronos Sponza scene.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#ifdef SPONZA_PRESENT
#import <UIKit/UIKit.h>
#import <QuartzCore/CAMetalLayer.h>
#ifdef SPONZA_PRESENT_TARGETS
#import <IOSurface/IOSurfaceRef.h>
#endif
#ifdef SPONZA_TEST_DEPTH_STORE
#include <dlfcn.h>
#include "turnip-render-modes.h"
#endif
#include <fcntl.h>
#include <stdatomic.h>
#include <unistd.h>
#endif
#include <math.h>
#include <simd/simd.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

enum { Draws=25, Vertices=190448, Triangles=262241, Textures=24, Samples=600, Warmup=8 };

typedef struct {
    float xyz[3], normal[3], uv[2];
} Vertex;

typedef struct {
    uint32_t vertexOffset, vertices, indexOffset, indices, texture;
} Primitive;

typedef struct {
    const uint8_t *next;
    const uint8_t *end;
} Reader;

typedef struct {
    double frame, encode, cpu, offcpu, commit, wait, gpu;
#ifdef SPONZA_PRESENT_AUDIT
    uint64_t drawable_begin_ns, begin_ns, commit_ns, done_ns;
    double gpu_begin_s, gpu_end_s;
#endif
} Sample;

static void fail(const char *reason)
{
    fprintf(stderr,"SPONZA_FAIL %s\n",reason);
    exit(2);
}

static const void *take(Reader *reader, size_t n)
{
    if (n > (size_t)(reader->end - reader->next))
        fail("truncated scene");
    const void *data=reader->next;
    reader->next += n;
    return data;
}

static uint32_t takeWord(Reader *reader)
{
    uint32_t value;
    memcpy(&value,take(reader,sizeof(value)),sizeof(value));
    return value;
}

static uint64_t now(void)
{
    return clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
}

static simd_float4x4 camera(unsigned frame, float aspect)
{
    // Sweep through the central aisle from both directions, with a varying
    // view of the colonnade. Every resolution gets the exact same frame poses.
    const float t=2.0f*(float)M_PI*(frame%240)/240.0f;
    const simd_float3 eye={6.5f*cosf(t), 1.95f + .28f*sinf(t*2.0f), -1.15f + 1.10f*sinf(t)};
    const simd_float3 target={1.1f*sinf(t), 3.1f + .65f*cosf(t*2.0f), .2f + .7f*cosf(t)};
    const simd_float3 f=simd_normalize(target-eye);
    const simd_float3 right=simd_normalize(simd_cross(f,(simd_float3){0,1,0}));
    const simd_float3 up=simd_cross(right,f);
    const float y=1.0f/tanf(58.0f*(float)M_PI/360.0f);
    const float x=y/aspect;
    const float scale=70.0f/(70.0f-.20f);
    return (simd_float4x4){ .columns={
        {x*right.x,y*up.x,scale*f.x,f.x},
        {x*right.y,y*up.y,scale*f.y,f.y},
        {x*right.z,y*up.z,scale*f.z,f.z},
        {-x*simd_dot(right,eye),-y*simd_dot(up,eye),-scale*(simd_dot(f,eye)+.20f),-simd_dot(f,eye)}
    }};
}

static id<MTLTexture> texture(id<MTLDevice> device, const uint8_t *data, size_t size)
{
    static const uint8_t magic[]={0xab,0x4b,0x54,0x58,0x20,0x31,0x31,0xbb,0x0d,0x0a,0x1a,0x0a};
    Reader in={data,data+size};
    uint32_t head[13];
    if (memcmp(take(&in,sizeof(magic)),magic,sizeof(magic))!=0)
        fail("texture is not KTX 1");
    memcpy(head,take(&in,sizeof(head)),sizeof(head));
    unsigned w=head[6],h=head[7],mips=head[11];
    if (head[0]!=0x04030201 || head[4]!=0x93d7 || head[10]!=1 ||
        !w || !h || w>4096 || h>4096 || (w&(w-1)) || (h&(h-1)) || !mips || mips>13)
        fail("unsupported KTX texture");
    take(&in,head[12]);
    MTLTextureDescriptor *shape=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:
        MTLPixelFormatASTC_8x8_sRGB width:w height:h mipmapped:mips>1];
    shape.mipmapLevelCount=mips;
    shape.usage=MTLTextureUsageShaderRead;
    shape.storageMode=MTLStorageModeShared;
    id<MTLTexture> result=[device newTextureWithDescriptor:shape];
    if (!result)
        fail("ASTC 8x8 texture allocation");
    for (unsigned level=0;level<mips;++level) {
        size_t row=((w+7)/8)*16;
        size_t count=takeWord(&in);
        if (count!=row*((h+7)/8))
            fail("invalid compressed level size");
        [result replaceRegion:MTLRegionMake2D(0,0,w,h) mipmapLevel:level
                  withBytes:take(&in,count) bytesPerRow:row];
        w=w>1?w/2:1;
        h=h>1?h/2:1;
    }
    if (in.next!=in.end)
        fail("trailing bytes in texture");
    return result;
}

static id<MTLTexture> decodedTexture(id<MTLDevice> device, const uint8_t *data, size_t size)
{
    Reader reader = {data, data + size};
    unsigned width = takeWord(&reader), height = takeWord(&reader);
    if (!width || !height || width > 2048 || height > 2048 ||
        (width & (width - 1)) || (height & (height - 1)) ||
        (size_t)width * height * 4 != (size_t)(reader.end - reader.next))
        fail("invalid decoded BGRA8 texture");
    MTLTextureDescriptor *shape = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:
        MTLPixelFormatBGRA8Unorm_sRGB width:width height:height mipmapped:NO];
    shape.usage = MTLTextureUsageShaderRead;
    shape.storageMode = MTLStorageModeShared;
    id<MTLTexture> result = [device newTextureWithDescriptor:shape];
    if (!result)
        fail("decoded BGRA8 texture allocation");
    [result replaceRegion:MTLRegionMake2D(0, 0, width, height) mipmapLevel:0
                withBytes:reader.next bytesPerRow:width * 4];
    return result;
}

static id<MTLTexture> attachment(id<MTLDevice> device, MTLPixelFormat format, unsigned w, unsigned h)
{
    MTLTextureDescriptor *shape=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format
        width:w height:h mipmapped:NO];
    shape.usage=MTLTextureUsageRenderTarget;
    shape.storageMode=MTLStorageModePrivate;
    id<MTLTexture> result=[device newTextureWithDescriptor:shape];
    if (!result) fail("offscreen attachment");
    return result;
}

#ifdef SPONZA_PRESENT_TARGETS
static id<MTLTexture> sharedColorAttachment(id<MTLDevice> device, unsigned width, unsigned height)
{
    NSDictionary *properties = @{
        (__bridge NSString *)kIOSurfaceWidth: @(width),
        (__bridge NSString *)kIOSurfaceHeight: @(height),
        (__bridge NSString *)kIOSurfaceBytesPerElement: @4,
        (__bridge NSString *)kIOSurfaceBytesPerRow: @(width * 4),
        (__bridge NSString *)kIOSurfacePixelFormat: @(0x42475241),
    };
    IOSurfaceRef surface = IOSurfaceCreate((__bridge CFDictionaryRef)properties);
    if (!surface) fail("shared color IOSurface");
    MTLTextureDescriptor *shape = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
        width:width height:height mipmapped:NO];
    shape.usage = MTLTextureUsageRenderTarget;
    shape.storageMode = MTLStorageModeShared;
    id<MTLTexture> texture = [device newTextureWithDescriptor:shape iosurface:surface plane:0];
    CFRelease(surface);
    if (!texture || !texture.iosurface || texture.storageMode != MTLStorageModeShared)
        fail("shared color texture");
    return texture;
}
#endif

static void checkPicture(id<MTLCommandQueue> queue,id<MTLTexture> image,unsigned width,unsigned height)
{
    NSUInteger row=(width*4+255)&~255u;
    id<MTLBuffer> pixels=[queue.device newBufferWithLength:row*height options:MTLResourceStorageModeShared];
    id<MTLCommandBuffer> cmd=[queue commandBuffer];
    id<MTLBlitCommandEncoder> blit=[cmd blitCommandEncoder];
    if (!pixels.contents || !blit) fail("pixel readback setup");
    [blit copyFromTexture:image sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0,0,0)
               sourceSize:MTLSizeMake(width,height,1) toBuffer:pixels destinationOffset:0
       destinationBytesPerRow:row destinationBytesPerImage:row*height];
    [blit endEncoding];
    [cmd commit];
    [cmd waitUntilCompleted];
    if (cmd.status!=MTLCommandBufferStatusCompleted) fail("pixel copy");
    uint64_t hash=UINT64_C(14695981039346656037);
    const uint32_t *samples=pixels.contents;
    unsigned colors=0, opaque=0, used[256]={0};
    const uint32_t clear=samples[0];
    unsigned changed=0;
    for (unsigned y=0;y<height;y+=8) {
        for (unsigned x=0;x<width;x+=8) {
            uint32_t pixel=samples[y*(row/4)+x];
            changed += pixel!=clear;
            opaque += (pixel>>24)>=250;
            unsigned color=((pixel>>21)&7)*32+((pixel>>13)&7)*4+((pixel>>6)&3);
            colors += !used[color]++;
            hash=(hash^pixel)*UINT64_C(1099511628211);
        }
    }
    if (changed<width*height/640 || colors<10 || opaque<width*height/80)
        fail("empty or uniform rendered frame");
    printf("SPONZA_PIXELS %ux%u hash=%016llx distinct=%u changed=%u\n",
           width,height,(unsigned long long)hash,colors,changed);
}

static int cmp(const void *a,const void *b)
{
    double x=*(const double *)a,y=*(const double *)b;
    return (x>y)-(x<y);
}

static size_t stats(char *out, size_t space, const char *label, const Sample samples[Samples], size_t field)
{
    double copy[Samples];
    for(unsigned i=0;i<Samples;++i)
        memcpy(&copy[i],(const char *)&samples[i]+field,sizeof(copy[i]));
    qsort(copy,Samples,sizeof(copy[0]),cmp);
    int written = snprintf(out, space, " %s_p50_us=%.3f %s_p95_us=%.3f %s_p99_us=%.3f",
           label,copy[Samples/2],label,copy[Samples*95/100-1],label,copy[Samples*99/100-1]);
    if (written < 0 || (size_t)written >= space) fail("timing record exceeds buffer");
    return (size_t)written;
}

#ifdef SPONZA_PRESENT
@interface SponzaPresentation : NSObject {
@public
    _Atomic(uint64_t) timestamps[Samples];
}
@end

@implementation SponzaPresentation
- (instancetype)init
{
    self = [super init];
    if (self) {
        for (unsigned i = 0; i < Samples; ++i)
            atomic_init(&timestamps[i], 0);
    }
    return self;
}
@end

static void reportPresentation(SponzaPresentation *presentation, const double drawableWait[Samples])
{
    double shown[Samples], gaps[Samples], acquire[Samples];
    unsigned count = 0;
    for (unsigned i = 0; i < Samples; ++i) {
        uint64_t stamp = atomic_load_explicit(&presentation->timestamps[i], memory_order_relaxed);
        if (stamp) shown[count++] = stamp;
        acquire[i] = drawableWait[i];
    }
    qsort(shown, count, sizeof(shown[0]), cmp);
    unsigned intervals = 0;
    for (unsigned i = 1; i < count; ++i) {
        if (shown[i] > shown[i - 1]) gaps[intervals++] = shown[i] - shown[i - 1];
    }
    qsort(gaps, intervals, sizeof(gaps[0]), cmp);
    qsort(acquire, Samples, sizeof(acquire[0]), cmp);
    printf("SPONZA_PRESENT_TIMING submitted=%u shown=%u intervals=%u drawable_p95_us=%.3f present_p95_us=%.3f present_p99_us=%.3f\n",
           Samples, count, intervals, acquire[Samples * 95 / 100 - 1],
           intervals ? gaps[(intervals * 95 - 1) / 100] : 0,
           intervals ? gaps[(intervals * 99 - 1) / 100] : 0);
}
#ifdef SPONZA_PRESENT_AUDIT
static void reportFrameSamples(const Sample samples[Samples], BOOL onscreen)
{
    // Use a fixed stride so all stages are compared on the same camera poses.
    for (unsigned i = 0; i < Samples; i += 11) {
        const Sample *sample = &samples[i];
        printf("SPONZA_PRESENT_FRAME %s index=%u host_ns=%llu/%llu/%llu/%llu gpu_s=%.9f/%.9f\n",
               onscreen ? "onscreen" : "offscreen", i,
               (unsigned long long)sample->drawable_begin_ns, (unsigned long long)sample->begin_ns,
               (unsigned long long)sample->commit_ns, (unsigned long long)sample->done_ns,
               sample->gpu_begin_s, sample->gpu_end_s);
    }
}
#endif
#endif

static void render(id<MTLCommandQueue> queue,id<MTLRenderPipelineState> pipeline,id<MTLDepthStencilState> depthState,
                   id<MTLBuffer> vertices,id<MTLBuffer> indices,const Primitive meshes[Draws],
                   NSArray<id<MTLTexture>> *textures,unsigned lod,unsigned width,unsigned height
#ifdef SPONZA_PRESENT
                   , CAMetalLayer *layer
#endif
#ifdef SPONZA_PRESENT_TARGETS
                   , BOOL sharedTarget
#endif
                   )
{
    MTLRenderPassDescriptor *pass=[MTLRenderPassDescriptor renderPassDescriptor];
    MTLRenderPassColorAttachmentDescriptor *color=pass.colorAttachments[0];
#ifdef SPONZA_PRESENT
    double drawableWait[Samples] = {0};
    SponzaPresentation *presentation = layer ? [SponzaPresentation new] : nil;
    if (!layer)
#endif
    {
#ifdef SPONZA_PRESENT_TARGETS
        if (sharedTarget)
            color.texture = sharedColorAttachment(queue.device, width, height);
        else
#endif
        color.texture=attachment(queue.device,MTLPixelFormatBGRA8Unorm,width,height);
    }
    color.loadAction=MTLLoadActionClear;
    color.storeAction=MTLStoreActionStore;
    color.clearColor=MTLClearColorMake(.04,.06,.10,1);
    pass.depthAttachment.texture=attachment(queue.device,MTLPixelFormatDepth32Float,width,height);
    pass.depthAttachment.loadAction=MTLLoadActionClear;
    pass.depthAttachment.storeAction=MTLStoreActionDontCare;
    pass.depthAttachment.clearDepth=1;
    Sample results[Samples];
    unsigned gpuSamples=0,cpuSamples=0;
    for (unsigned i=0;i<Samples+Warmup;++i) @autoreleasepool {
        simd_float4x4 view=camera(i,(float)width/height);
#ifdef SPONZA_PRESENT
        id<CAMetalDrawable> drawable = nil;
        uint64_t wanted = 0;
        if (layer) {
            wanted = now();
            drawable = [layer nextDrawable];
            if (!drawable || drawable.texture.width != width || drawable.texture.height != height)
                fail("Sponza drawable unavailable or incorrect size");
#ifdef SPONZA_PRESENT_LAYOUT
            if (i < Warmup) {
                id<MTLTexture> texture = drawable.texture;
                printf("SPONZA_DRAWABLE frame=%u surface=%s storage=%lu size=%lux%lu\n",
                       i, texture.iosurface ? "yes" : "no", (unsigned long)texture.storageMode,
                       (unsigned long)texture.width, (unsigned long)texture.height);
            }
#endif
            if (i >= Warmup) drawableWait[i - Warmup] = (now() - wanted) / 1000.0;
            color.texture = drawable.texture;
        }
#endif
        uint64_t start=now(),cpu=clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID);
        id<MTLCommandBuffer> cmd=[queue commandBuffer];
        id<MTLRenderCommandEncoder> encoder=[cmd renderCommandEncoderWithDescriptor:pass];
        if (!encoder) fail("render encoder");
        [encoder setRenderPipelineState:pipeline];
        [encoder setDepthStencilState:depthState];
        [encoder setVertexBytes:&view length:sizeof(view) atIndex:1];
        for (unsigned draw=0;draw<Draws;++draw) {
            const Primitive *mesh=&meshes[draw];
            id<MTLTexture> map=textures[mesh->texture];
            uint32_t params[]={ (uint32_t)map.width>>lod,(uint32_t)map.height>>lod,lod,0 };
            [encoder setVertexBuffer:vertices offset:(size_t)mesh->vertexOffset*sizeof(Vertex) atIndex:0];
            [encoder setFragmentTexture:map atIndex:0];
            [encoder setFragmentBytes:params length:sizeof(params) atIndex:0];
            [encoder drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:mesh->indices
                                 indexType:MTLIndexTypeUInt16 indexBuffer:indices
                          indexBufferOffset:(size_t)mesh->indexOffset*sizeof(uint16_t)];
        }
        [encoder endEncoding];
#ifdef SPONZA_PRESENT
        if (drawable) {
            color.texture = nil;
            if (i >= Warmup && [drawable respondsToSelector:@selector(addPresentedHandler:)]) {
                unsigned sample = i - Warmup;
                [drawable addPresentedHandler:^(id<MTLDrawable> displayed) {
                    CFTimeInterval shown = displayed.presentedTime;
                    if (isfinite(shown) && shown > 0)
                        atomic_store_explicit(&presentation->timestamps[sample], (uint64_t)(shown * 1e6), memory_order_relaxed);
                }];
            }
            [cmd presentDrawable:drawable];
        }
#endif
        uint64_t cpuEnd=clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID);
        uint64_t encoded=now();
        [cmd commit];
        uint64_t committed=now();
        [cmd waitUntilCompleted];
        uint64_t done=now();
        if (cmd.status!=MTLCommandBufferStatusCompleted) {
            fprintf(stderr,"SPONZA_COMMAND_ERROR %s\n",cmd.error.description.UTF8String);
            fail("GPU submission");
        }
        if (i<Warmup) continue;
        double gpuStart=cmd.GPUStartTime,gpuEnd=cmd.GPUEndTime;
        bool gpuOK=isfinite(gpuEnd) && gpuStart>0 && gpuEnd>gpuStart;
        bool cpuOK=cpu>0 && cpuEnd>=cpu;
        gpuSamples+=gpuOK;
        cpuSamples+=cpuOK;
        double encodeUs = (encoded - start) / 1000.0;
        double cpuUs = cpuOK ? (cpuEnd - cpu) / 1000.0 : 0;
        results[i-Warmup]=(Sample){
            (done-start)/1000.0, encodeUs, cpuUs, cpuOK ? fmax(0.0, encodeUs - cpuUs) : 0,
            (committed-encoded)/1000.0,(done-committed)/1000.0,gpuOK?(gpuEnd-gpuStart)*1e6:0,
#ifdef SPONZA_PRESENT_AUDIT
            wanted ? wanted : start, start, committed, done, gpuOK ? gpuStart : 0, gpuOK ? gpuEnd : 0,
#endif
        };
    }
#ifdef SPONZA_PRESENT
    if (layer) {
        // Let the final drawable callbacks arrive before publishing their coverage.
        printf("SPONZA_PRESENT_ONSCREEN_END at_us=%llu\n", (unsigned long long)(now() / 1000));
        [NSThread sleepForTimeInterval:0.25];
        reportPresentation(presentation, drawableWait);
    } else
#endif
        checkPicture(queue,color.texture,width,height);
    char line[1024];
    int prefix = snprintf(line, sizeof(line),
        "SPONZA_WINDOW width=%u height=%u frames=%u draws=%u triangles=%u cpu_samples=%u gpu_samples=%u",
        width, height, Samples, Draws, Triangles, cpuSamples, gpuSamples);
    if (prefix < 0 || (size_t)prefix >= sizeof(line))
        fail("timing header exceeds buffer");
    size_t used = (size_t)prefix;
    used += stats(line + used, sizeof(line) - used, "wall", results, offsetof(Sample, frame));
    used += stats(line + used, sizeof(line) - used, "encode", results, offsetof(Sample, encode));
    if (cpuSamples == Samples) {
        used += stats(line + used, sizeof(line) - used, "cpu", results, offsetof(Sample, cpu));
        used += stats(line + used, sizeof(line) - used, "offcpu", results, offsetof(Sample, offcpu));
    }
    used += stats(line + used, sizeof(line) - used, "commit", results, offsetof(Sample, commit));
    used += stats(line + used, sizeof(line) - used, "wait", results, offsetof(Sample, wait));
    if (gpuSamples == Samples)
        stats(line + used, sizeof(line) - used, "gpu", results, offsetof(Sample, gpu));
    puts(line);
#ifdef SPONZA_PRESENT_AUDIT
    reportFrameSamples(results, layer != nil);
#endif
    fflush(stdout);
}

#ifdef SPONZA_PRESENT
static void runScene(NSString *scenePath, NSString *libraryPath, id<MTLDevice> device, CAMetalLayer *layer)
#else
int main(int argc,char **argv)
#endif
{
    @autoreleasepool {
#ifndef SPONZA_PRESENT
        if (argc!=3) fail("expected baked scene and Metal library paths");
        id<MTLDevice> device=MTLCreateSystemDefaultDevice();
        NSString *scenePath = [NSString stringWithUTF8String:argv[1]];
        NSString *libraryPath = [NSString stringWithUTF8String:argv[2]];
#endif
        if (!device) fail("MTLCreateSystemDefaultDevice");
        id<MTLCommandQueue> queue=[device newCommandQueue];
        if (!queue) fail("command queue");
        NSData *scene=[NSData dataWithContentsOfFile:scenePath options:NSDataReadingMappedIfSafe error:NULL];
        if (scene.length<24) fail("scene file");
        Reader in={scene.bytes,(const uint8_t *)scene.bytes+scene.length};
        const uint8_t *magic = take(&in, 8);
        bool decoded = memcmp(magic, "DSPONZ02", 8) == 0;
        if ((!decoded && memcmp(magic, "DSPONZ01", 8) != 0) || takeWord(&in)!=Draws || takeWord(&in)!=Vertices
            || takeWord(&in)!=Triangles*3 || takeWord(&in)!=Textures)
            fail("scene header");
        Primitive meshes[Draws];
        memcpy(meshes,take(&in,sizeof(meshes)),sizeof(meshes));
        for (unsigned n=0;n<Draws;++n) {
            Primitive m=meshes[n];
            if (m.vertexOffset>=Vertices || !m.vertices || m.vertices>Vertices-m.vertexOffset
                || m.indexOffset>=Triangles*3 || !m.indices || m.indices>Triangles*3-m.indexOffset
                || m.indices%3 || m.texture>=Textures)
                fail("scene primitive bounds");
        }
        size_t vertexBytes=Vertices*sizeof(Vertex), indexBytes=Triangles*3*sizeof(uint16_t);
        id<MTLBuffer> vertices=[device newBufferWithBytes:take(&in,vertexBytes) length:vertexBytes options:0];
        id<MTLBuffer> indices=[device newBufferWithBytes:take(&in,indexBytes) length:indexBytes options:0];
        if(!vertices || !indices) fail("geometry upload");
        NSMutableArray<id<MTLTexture>> *textures=[NSMutableArray arrayWithCapacity:Textures];
        for(unsigned i=0;i<Textures;++i) {
            size_t n=takeWord(&in);
            const uint8_t *asset = take(&in, n);
            [textures addObject:decoded ? decodedTexture(device, asset, n) : texture(device, asset, n)];
        }
        if(in.next!=in.end) fail("trailing bytes in scene file");
        NSError *error=nil;
        printf("SPONZA_TEXTURES format=%s\n", decoded ? "bgra8" : "astc");
        uint64_t load=now();
        NSData *data=[NSData dataWithContentsOfFile:libraryPath];
        if(!data.length) fail("Metal library file");
        dispatch_data_t shader=dispatch_data_create(data.bytes,data.length,NULL,DISPATCH_DATA_DESTRUCTOR_DEFAULT);
        id<MTLLibrary> library=[device newLibraryWithData:shader error:&error];
        if(!library) {
            fprintf(stderr,"SPONZA_LIBRARY_ERROR %s\n",error.description.UTF8String);
            fail("Metal library load");
        }
        uint64_t loaded=now();
        MTLVertexDescriptor * layout=[MTLVertexDescriptor vertexDescriptor];
        layout.attributes[0].format=MTLVertexFormatFloat3;
        layout.attributes[0].offset=offsetof(Vertex,xyz);
        layout.attributes[1].format=MTLVertexFormatFloat3;
        layout.attributes[1].offset=offsetof(Vertex,normal);
        layout.attributes[2].format=MTLVertexFormatFloat2;
        layout.attributes[2].offset=offsetof(Vertex,uv);
        layout.layouts[0].stride=sizeof(Vertex);
        MTLRenderPipelineDescriptor *state=[MTLRenderPipelineDescriptor new];
        state.vertexFunction=[library newFunctionWithName:@"meshVertex"];
        state.fragmentFunction=[library newFunctionWithName:@"meshFragment"];
        if(!state.vertexFunction || !state.fragmentFunction) fail("Metal entry points");
        state.vertexDescriptor=layout;
        state.colorAttachments[0].pixelFormat=MTLPixelFormatBGRA8Unorm;
        state.depthAttachmentPixelFormat=MTLPixelFormatDepth32Float;
        id<MTLRenderPipelineState> pipeline=[device newRenderPipelineStateWithDescriptor:state error:&error];
        if(!pipeline) {
            fprintf(stderr,"SPONZA_PIPELINE_ERROR %s\n",error.description.UTF8String);
            fail("pipeline creation");
        }
        printf("SPONZA_PIPELINE load_us=%llu create_us=%llu\n",
              (unsigned long long)((loaded-load)/1000),(unsigned long long)((now()-loaded)/1000));
        MTLDepthStencilDescriptor *desc=[MTLDepthStencilDescriptor new];
        desc.depthCompareFunction=MTLCompareFunctionLess;
        desc.depthWriteEnabled=YES;
        id<MTLDepthStencilState> depth=[device newDepthStencilStateWithDescriptor:desc];
        if(!depth) fail("depth state");
#ifdef SPONZA_PRESENT
  #ifdef SPONZA_TEST_DEPTH_STORE
        if (!enable_turnip_render_stats()) fail("Turnip counters unavailable");
        typedef uint64_t (*DepthDiscardCount)(void);
        DepthDiscardCount discardCount = (DepthDiscardCount)dlsym(turnip_stats_handle, "tu_dada_depth_discard_count");
        if (!discardCount) fail("Turnip depth discard counter unavailable");
        uint64_t counts[TURNIP_RENDER_COUNTERS];
        turnip_render_stats(counts);
        uint64_t skipped = discardCount();
  #endif
        printf("SPONZA_PRESENT_OFFSCREEN_BEGIN pid=%d at_us=%llu\n", getpid(), (unsigned long long)(now() / 1000));
#ifdef SPONZA_PRESENT_TARGETS
        for (unsigned phase = 0; phase < 4; ++phase) {
            BOOL shared = phase == 1 || phase == 2;
            printf("SPONZA_TARGET_BEGIN phase=%u target=%s\n", phase + 1, shared ? "iosurface" : "private");
            render(queue,pipeline,depth,vertices,indices,meshes,textures,decoded ? 0 : 1,2560,1440,nil,shared);
            printf("SPONZA_TARGET_END phase=%u\n", phase + 1);
        }
        printf("SPONZA_PRESENT_ONSCREEN_BEGIN pid=%d at_us=%llu\n", getpid(), (unsigned long long)(now() / 1000));
        render(queue,pipeline,depth,vertices,indices,meshes,textures,decoded ? 0 : 1,2560,1440,layer,NO);
#else
        render(queue,pipeline,depth,vertices,indices,meshes,textures,decoded ? 0 : 1,2560,1440,nil);
        printf("SPONZA_PRESENT_ONSCREEN_BEGIN pid=%d at_us=%llu\n", getpid(), (unsigned long long)(now() / 1000));
        render(queue,pipeline,depth,vertices,indices,meshes,textures,decoded ? 0 : 1,2560,1440,layer);
#endif
  #ifdef SPONZA_TEST_DEPTH_STORE
        print_turnip_render_modes(Draws, counts);
        printf("SPONZA_DEPTH_DISCARD applied=%llu\n", (unsigned long long)(discardCount() - skipped));
  #endif
        printf("SPONZA_PRESENT_PASS at_us=%llu\n", (unsigned long long)(now() / 1000));
#else
        render(queue,pipeline,depth,vertices,indices,meshes,textures,decoded ? 0 : 1,1280,720);
        render(queue,pipeline,depth,vertices,indices,meshes,textures,decoded ? 0 : 1,2560,1440);
        render(queue,pipeline,depth,vertices,indices,meshes,textures,decoded ? 0 : 1,1280,720);
        puts("SPONZA_PASS");
#endif
    }
}

#ifdef SPONZA_PRESENT
@interface SponzaView : UIView
@end

@implementation SponzaView
+ (Class)layerClass
{
    return CAMetalLayer.class;
}
@end

@interface SponzaController : UIViewController {
    BOOL _started;
}
@end

@implementation SponzaController
- (void)loadView
{
    UIView *background = [UIView new];
    background.backgroundColor = UIColor.blackColor;
    self.view = background;
}

- (void)viewDidAppear:(BOOL)animated
{
    [super viewDidAppear:animated];
    if (_started) return;
    _started = YES;

    CGFloat width = MIN(CGRectGetWidth(self.view.bounds), CGRectGetHeight(self.view.bounds) * 16 / 9);
    CGFloat height = width * 9 / 16;
    CGRect frame = CGRectMake(0, 0, width, height);
    SponzaView *view = [[SponzaView alloc] initWithFrame:frame];
    view.center = CGPointMake(CGRectGetMidX(self.view.bounds), CGRectGetMidY(self.view.bounds));
    view.autoresizingMask = UIViewAutoresizingFlexibleLeftMargin | UIViewAutoresizingFlexibleRightMargin |
        UIViewAutoresizingFlexibleTopMargin | UIViewAutoresizingFlexibleBottomMargin;
    [self.view addSubview:view];
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (!device) fail("Metal device unavailable");
    CAMetalLayer *layer = (CAMetalLayer *)view.layer;
    layer.device = device;
    layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
    layer.framebufferOnly = YES;
    layer.drawableSize = CGSizeMake(2560, 1440);

    NSBundle *bundle = NSBundle.mainBundle;
    NSString *scene = @"/redwood/share/sponza-scene.bin";
    NSString *shader = [bundle pathForResource:@"mesh" ofType:@"metallib"];
    if (!shader) fail("bundled Sponza shader unavailable");
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        runScene(scene, shader, device, layer);
    });
}
@end

@interface SponzaSceneDelegate : UIResponder <UIWindowSceneDelegate>
@property (strong, nonatomic) UIWindow *window;
@end

@implementation SponzaSceneDelegate
- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options
{
    self.window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    self.window.rootViewController = [SponzaController new];
    [self.window makeKeyAndVisible];
}
@end

@interface SponzaAppDelegate : UIResponder <UIApplicationDelegate>
@end

@implementation SponzaAppDelegate
- (UISceneConfiguration *)application:(UIApplication *)app configurationForConnectingSceneSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options
{
    UISceneConfiguration *config = [[UISceneConfiguration alloc] initWithName:nil sessionRole:session.role];
    config.delegateClass = SponzaSceneDelegate.class;
    return config;
}
@end

int main(int argc, char **argv)
{
    @autoreleasepool {
        int console = open("/dev/console", O_WRONLY);
        if (console >= 0) {
            dup2(console, STDOUT_FILENO);
            dup2(console, STDERR_FILENO);
            close(console);
        }
        setvbuf(stdout, NULL, _IOLBF, 0);
#ifdef SPONZA_PRESENT_LAYOUT
        if (setenv("TU_DEBUG", "layout", 1) != 0) fail("enable Turnip layout logging");
#endif
#ifdef SPONZA_TEST_DEPTH_STORE
        int parameter = open("/redwood/share/sponza-depth-discard", O_RDONLY);
        char setting[2];
        if (parameter < 0 || read(parameter, setting, sizeof(setting)) != sizeof(setting) ||
            (setting[0] != '0' && setting[0] != '1') || !setting[1] || !strchr("aglbp", setting[1]))
            fail("read depth discard trial setting");
        close(parameter);
        char mode[] = {setting[0], 0};
        const char *specialize = setting[1] == 'b' ? "0" : setting[1] == 'p' ? "private" : "1";
        if (setenv("DADA_DISCARD_FINAL_DEPTH", mode, 1) != 0 ||
            setenv("DADA_SPECIALIZE_FEEDBACK_PIPELINES", specialize, 1) != 0)
            fail("configure depth discard trial");
        if (setting[1] == 'g' && setenv("TU_DEBUG", "gmem", 1) != 0)
            fail("force GMEM for depth discard trial");
        if (setting[1] == 'l' && setenv("TU_DADA_LINEAR_SYSMEM", "1", 1) != 0)
            fail("configure linear target route");
        const char *route = "auto";
        switch (setting[1]) {
            case 'g': route = "gmem"; break;
            case 'l': route = "linear"; break;
            case 'b': route = "default"; break;
            case 'p': route = "private"; break;
        }
        printf("SPONZA_DEPTH_DISCARD requested=%s route=%s\n", mode, route);
#endif
        printf("SPONZA_PRESENT_LAUNCHED pid=%d\n", getpid());
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(SponzaAppDelegate.class));
    }
}
#endif

