// Timed, offscreen Metal replay of the Khronos Sponza scene.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <math.h>
#include <simd/simd.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

enum { Draws=25, Vertices=190448, Triangles=262241, Textures=24, Samples=600, Warmup=8 };
#ifndef SPONZA_MAX_IN_FLIGHT
#define SPONZA_MAX_IN_FLIGHT 1
#endif
enum { InFlight = SPONZA_MAX_IN_FLIGHT };
_Static_assert(InFlight == 1 || InFlight == 2, "unsupported Sponza queue depth");
#ifndef SPONZA_STATIC_BINDINGS
#define SPONZA_STATIC_BINDINGS 0
#endif
enum { MaterialStride = 256 };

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

static MTLRenderPassDescriptor *makePass(id<MTLDevice> device, unsigned width, unsigned height)
{
    MTLRenderPassDescriptor *pass=[MTLRenderPassDescriptor renderPassDescriptor];
    MTLRenderPassColorAttachmentDescriptor *color=pass.colorAttachments[0];
    color.texture=attachment(device,MTLPixelFormatBGRA8Unorm,width,height);
    color.loadAction=MTLLoadActionClear;
    color.storeAction=MTLStoreActionStore;
    color.clearColor=MTLClearColorMake(.04,.06,.10,1);
    pass.depthAttachment.texture=attachment(device,MTLPixelFormatDepth32Float,width,height);
    pass.depthAttachment.loadAction=MTLLoadActionClear;
    pass.depthAttachment.storeAction=MTLStoreActionDontCare;
    pass.depthAttachment.clearDepth=1;
    return pass;
}

static void finish(id<MTLCommandBuffer> command, uint64_t began,
                   uint64_t committed, Sample *sample, unsigned *gpuSamples)
{
    [command waitUntilCompleted];
    uint64_t done=now();
    if (command.status!=MTLCommandBufferStatusCompleted) {
        fprintf(stderr,"SPONZA_COMMAND_ERROR %s\n",command.error.description.UTF8String);
        fail("GPU submission");
    }
    if (!sample) return;
    sample->frame=(done-began)/1000.0;
    sample->wait=(done-committed)/1000.0;
    double gpuStart=command.GPUStartTime,gpuEnd=command.GPUEndTime;
    if (isfinite(gpuEnd) && gpuStart>0 && gpuEnd>gpuStart) {
        sample->gpu=(gpuEnd-gpuStart)*1e6;
        ++*gpuSamples;
    }
}

static id<MTLBuffer> makeMaterialParameters(id<MTLDevice> device, NSArray<id<MTLTexture>> *textures, unsigned lod)
{
    id<MTLBuffer> result=[device newBufferWithLength:Textures*MaterialStride options:MTLResourceStorageModeShared];
    uint8_t *contents=result.contents;
    if (!contents) fail("material buffer");
    memset(contents,0,result.length);
    for (unsigned texture=0;texture<Textures;++texture) {
        id<MTLTexture> map=textures[texture];
        const uint32_t words[]={(uint32_t)map.width>>lod,(uint32_t)map.height>>lod,lod,0};
        memcpy(contents+texture*MaterialStride,words,sizeof(words));
    }
    return result;
}

static void render(id<MTLCommandQueue> queue,id<MTLRenderPipelineState> pipeline,id<MTLDepthStencilState> depthState,
                   id<MTLBuffer> vertices,id<MTLBuffer> indices,const Primitive meshes[Draws],
                   NSArray<id<MTLTexture>> *textures,id<MTLBuffer> materials,unsigned lod,unsigned width,unsigned height)
{
    MTLRenderPassDescriptor *passes[InFlight];
    id<MTLCommandBuffer> commands[InFlight]={nil};
    uint64_t started[InFlight]={0},submitted[InFlight]={0};
    for (unsigned slot=0;slot<InFlight;++slot)
        passes[slot]=makePass(queue.device,width,height);
    Sample results[Samples]={0};
    unsigned gpuSamples=0,cpuSamples=0,nextRetire=0;
    uint64_t throughputStart=0, throughputEnd=0;
    for (unsigned i=0;i<Samples+Warmup;++i) @autoreleasepool {
        if (i==Warmup && nextRetire<i) {
            const unsigned retired=nextRetire++ % InFlight;
            finish(commands[retired],started[retired],submitted[retired],NULL,&gpuSamples);
            commands[retired]=nil;
        }
        const unsigned slot=i % InFlight;
        simd_float4x4 view=camera(i,(float)width/height);
        uint64_t start=now(),cpu=clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID);
        if (i==Warmup) throughputStart=start;
        id<MTLCommandBuffer> cmd=[queue commandBuffer];
        id<MTLRenderCommandEncoder> encoder=[cmd renderCommandEncoderWithDescriptor:passes[slot]];
        if (!encoder) fail("render encoder");
        [encoder setRenderPipelineState:pipeline];
        [encoder setDepthStencilState:depthState];
        [encoder setVertexBytes:&view length:sizeof(view) atIndex:1];
        if (materials) {
            [encoder setVertexBuffer:vertices offset:0 atIndex:0];
            [encoder setFragmentBuffer:materials offset:0 atIndex:0];
        }
        for (unsigned draw=0;draw<Draws;++draw) {
            const Primitive *mesh=&meshes[draw];
            id<MTLTexture> map=textures[mesh->texture];
            [encoder setFragmentTexture:map atIndex:0];
            const size_t indexOffset=(size_t)mesh->indexOffset*sizeof(uint16_t);
            if (materials) {
                [encoder setFragmentBufferOffset:mesh->texture*MaterialStride atIndex:0];
                [encoder drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:mesh->indices
                                     indexType:MTLIndexTypeUInt16 indexBuffer:indices indexBufferOffset:indexOffset
                                 instanceCount:1 baseVertex:mesh->vertexOffset baseInstance:0];
            } else {
                uint32_t params[]={ (uint32_t)map.width>>lod,(uint32_t)map.height>>lod,lod,0 };
                [encoder setVertexBuffer:vertices offset:(size_t)mesh->vertexOffset*sizeof(Vertex) atIndex:0];
                [encoder setFragmentBytes:params length:sizeof(params) atIndex:0];
                [encoder drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:mesh->indices
                                     indexType:MTLIndexTypeUInt16 indexBuffer:indices indexBufferOffset:indexOffset];
            }
        }
        [encoder endEncoding];
        uint64_t cpuEnd=clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID);
        uint64_t encoded=now();
        [cmd commit];
        uint64_t committed=now();
        commands[slot]=cmd;
        started[slot]=start;
        submitted[slot]=committed;
        if (i>=Warmup) {
            bool cpuOK=cpu>0 && cpuEnd>=cpu;
            cpuSamples+=cpuOK;
            double encodeUs=(encoded-start)/1000.0;
            double cpuUs=cpuOK ? (cpuEnd-cpu)/1000.0 : 0;
            results[i-Warmup]=(Sample){
                .encode=encodeUs,.cpu=cpuUs,.offcpu=cpuOK ? fmax(0.0,encodeUs-cpuUs) : 0,
                .commit=(committed-encoded)/1000.0
            };
        }
        if (i+1-nextRetire==InFlight) {
            const unsigned frame=nextRetire++;
            const unsigned retired=frame % InFlight;
            finish(commands[retired],started[retired],submitted[retired],
                   frame<Warmup ? NULL : &results[frame-Warmup],&gpuSamples);
            commands[retired]=nil;
        }
    }
    for (;nextRetire<Samples+Warmup;++nextRetire) {
        const unsigned slot=nextRetire % InFlight;
        finish(commands[slot],started[slot],submitted[slot],&results[nextRetire-Warmup],&gpuSamples);
        commands[slot]=nil;
    }
    throughputEnd=now();
    checkPicture(queue,passes[(Samples+Warmup-1) % InFlight].colorAttachments[0].texture,width,height);
    printf("SPONZA_QUEUE depth=%u width=%u height=%u frames=%u total_ns=%llu\n",
           InFlight,width,height,Samples,(unsigned long long)(throughputEnd-throughputStart));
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
    fflush(stdout);
}

int main(int argc,char **argv)
{
    @autoreleasepool {
        if (argc!=3) fail("expected baked scene and Metal library paths");
        id<MTLDevice> device=MTLCreateSystemDefaultDevice();
        if (!device) fail("MTLCreateSystemDefaultDevice");
        id<MTLCommandQueue> queue=[device newCommandQueue];
        if (!queue) fail("command queue");
        NSData *scene=[NSData dataWithContentsOfFile:[NSString stringWithUTF8String:argv[1]]
                                           options:NSDataReadingMappedIfSafe error:NULL];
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
        NSData *data=[NSData dataWithContentsOfFile:[NSString stringWithUTF8String:argv[2]]];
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
        const unsigned lod=decoded ? 0 : 1;
        id<MTLBuffer> materials=SPONZA_STATIC_BINDINGS ? makeMaterialParameters(device,textures,lod) : nil;
        render(queue,pipeline,depth,vertices,indices,meshes,textures,materials,lod,1280,720);
        render(queue,pipeline,depth,vertices,indices,meshes,textures,materials,lod,2560,1440);
        render(queue,pipeline,depth,vertices,indices,meshes,textures,materials,lod,1280,720);
        puts("SPONZA_PASS");
    }
}

