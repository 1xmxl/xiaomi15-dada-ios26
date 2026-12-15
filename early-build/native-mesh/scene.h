#pragma once

#import <Metal/Metal.h>

#include "mesh_geometry.h"

static id<MTLTexture> make_texture(id<MTLDevice> device, MTLPixelFormat format,
                                  NSUInteger w, NSUInteger h, MTLTextureUsage usage)
{
    MTLTextureDescriptor *d = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format
        width:w height:h mipmapped:NO];
    d.usage = usage;
    d.storageMode = format == MTLPixelFormatDepth32Float ? MTLStorageModePrivate :
        MTLStorageModeShared;
    return [device newTextureWithDescriptor:d];
}

static id<MTLTexture> make_pattern(id<MTLDevice> device, BOOL farLayer, unsigned phase)
{
    id<MTLTexture> pattern = make_texture(device, MTLPixelFormatBGRA8Unorm,
        TEXELS, TEXELS, MTLTextureUsageShaderRead);
    uint32_t texels[TEXELS][TEXELS];
    for (unsigned y = 0; y < TEXELS; y++)
        for (unsigned x = 0; x < TEXELS; x++)
            texels[y][x] = farLayer ? occluded : (((x / 8) ^ (y / 8) ^ phase) & 1) ? dark : bright;
    [pattern replaceRegion:MTLRegionMake2D(0, 0, TEXELS, TEXELS) mipmapLevel:0
        withBytes:texels bytesPerRow:sizeof(texels[0])];
    return pattern;
}

static id<MTLRenderPipelineState> make_pipeline(id<MTLDevice> device, id<MTLLibrary> library,
                                                 NSError **error, BOOL blend)
{
    MTLVertexDescriptor *vertexDesc = [MTLVertexDescriptor vertexDescriptor];
    vertexDesc.attributes[0].format = MTLVertexFormatFloat4;
    vertexDesc.layouts[0].stride = sizeof(struct vertex);
    MTLRenderPipelineDescriptor *pipelineDesc = [MTLRenderPipelineDescriptor new];
    pipelineDesc.vertexFunction = [library newFunctionWithName:@"meshVertex"];
    pipelineDesc.fragmentFunction = [library newFunctionWithName:@"meshFragment"];
    pipelineDesc.vertexDescriptor = vertexDesc;
    MTLRenderPipelineColorAttachmentDescriptor *color = pipelineDesc.colorAttachments[0];
    color.pixelFormat = MTLPixelFormatBGRA8Unorm;
    if (blend) {
        color.blendingEnabled = YES;
        color.sourceRGBBlendFactor = MTLBlendFactorBlendColor;
        color.destinationRGBBlendFactor = MTLBlendFactorOneMinusBlendColor;
        color.sourceAlphaBlendFactor = MTLBlendFactorOne;
        color.destinationAlphaBlendFactor = MTLBlendFactorZero;
    }
    pipelineDesc.depthAttachmentPixelFormat = MTLPixelFormatDepth32Float;
    if (!pipelineDesc.vertexFunction || !pipelineDesc.fragmentFunction) {
        return nil;
    }
    return [device newRenderPipelineStateWithDescriptor:pipelineDesc error:error];
}

static inline void encode_mesh_with_binding(id<MTLRenderCommandEncoder> encoder, id<MTLRenderPipelineState> pipeline,
                        id<MTLDepthStencilState> depthState, id<MTLBuffer> vertices,
                        id<MTLBuffer> index, id<MTLTexture> nearPattern, id<MTLTexture> farPattern,
                        unsigned cubes, unsigned rounds, BOOL reuseVertexBuffer)
{
    [encoder setRenderPipelineState:pipeline];
    [encoder setDepthStencilState:depthState];
    if (reuseVertexBuffer)
        [encoder setVertexBuffer:vertices offset:0 atIndex:0];
    // Submit near geometry first so depth loss exposes red in the readback.
    for (unsigned layer = 0; layer < 2; layer++) {
        [encoder setFragmentTexture:(layer == 0 ? nearPattern : farPattern) atIndex:0];
        for (unsigned draw = 0; draw < cubes * rounds; draw++) {
            NSUInteger offset = (layer * CUBES + draw % cubes) * (VERTICES * sizeof(struct vertex));
            if (reuseVertexBuffer)
                [encoder setVertexBufferOffset:offset atIndex:0];
            else
                [encoder setVertexBuffer:vertices offset:offset atIndex:0];
            [encoder drawIndexedPrimitives:MTLPrimitiveTypeTriangle
                indexCount:sizeof(indices) / sizeof(indices[0])
                indexType:MTLIndexTypeUInt16 indexBuffer:index indexBufferOffset:0];
        }
    }
}

static inline void encode_mesh(id<MTLRenderCommandEncoder> encoder, id<MTLRenderPipelineState> pipeline,
                               id<MTLDepthStencilState> depthState, id<MTLBuffer> vertices,
                               id<MTLBuffer> index, id<MTLTexture> nearPattern, id<MTLTexture> farPattern,
                               unsigned cubes, unsigned rounds)
{
    encode_mesh_with_binding(encoder, pipeline, depthState, vertices, index, nearPattern, farPattern, cubes, rounds, NO);
}
