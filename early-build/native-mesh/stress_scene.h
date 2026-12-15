#pragma once

#include <math.h>

enum { STRESS_POSES = 240, STRESS_COLUMNS = 3, STRESS_ROWS = 8 };
#ifdef MESH_HEAVY_TRIAL
#ifndef MESH_STRESS_BLEND_PASSES
#define MESH_STRESS_BLEND_PASSES 6
#endif
enum { STRESS_REPETITIONS = 36, STRESS_BLEND_PASSES = MESH_STRESS_BLEND_PASSES };
static const struct vertex stress_fullscreen[] = {
    {-1, -1, 0, 1}, {3, -1, 0, 1}, {-1, 3, 0, 1},
};
#else
enum { STRESS_REPETITIONS = 12 };
#endif

struct stress_geometry {
    const float (*positions)[3];
    size_t vertex_count;
    const uint16_t *indices;
    size_t index_count;
};

#include "stress_models.inc"

enum { STRESS_MODELS = sizeof(stressGeometry) / sizeof(stressGeometry[0]) };

static id<MTLBuffer> make_stress_vertices(id<MTLDevice> device, const struct stress_geometry *geometry,
                                         double aspect)
{
    id<MTLBuffer> poses = [device newBufferWithLength:STRESS_POSES * geometry->vertex_count * sizeof(struct vertex)
                                              options:MTLResourceStorageModeShared];
    struct vertex *vertices = poses.contents;
    if (!vertices)
        return nil;
    for (unsigned pose = 0; pose < STRESS_POSES; pose++) {
        float angle = (float)(2.0 * M_PI * pose / STRESS_POSES);
        float cosine = cosf(angle), sine = sinf(angle);
        for (size_t i = 0; i < geometry->vertex_count; i++) {
            const float *p = geometry->positions[i];
            float x = cosine * p[0] + sine * p[2];
            float z = -sine * p[0] + cosine * p[2];
            float y = 0.9f * p[1] - 0.32f * z;
            float depth = 0.32f * p[1] + 0.9f * z;
            float w = 1.0f + 0.12f * depth;
            float scale_x = aspect > 1.0 ? 0.86f / aspect : 0.86f;
            float scale_y = aspect < 1.0 ? 0.86f * aspect : 0.86f;
            *vertices++ = (struct vertex){scale_x * x, scale_y * y, w * (0.5f + 0.39f * depth), w};
        }
    }
    return poses;
}

static void encode_stress_scene(id<MTLRenderCommandEncoder> encoder, id<MTLRenderPipelineState> pipeline,
                                id<MTLDepthStencilState> depthState, id<MTLBuffer> __strong *vertices,
                                id<MTLBuffer> __strong *indices, id<MTLTexture> __strong *patterns,
                                NSUInteger width, NSUInteger height, unsigned pose)
{
    [encoder setRenderPipelineState:pipeline];
    [encoder setDepthStencilState:depthState];
    for (unsigned row = 0; row < STRESS_ROWS; row++) {
        for (unsigned col = 0; col < STRESS_COLUMNS; col++) {
            unsigned model = (row + col) % STRESS_MODELS;
            const struct stress_geometry *geometry = &stressGeometry[model];
            MTLViewport area = {width * col / (double)STRESS_COLUMNS, height * row / (double)STRESS_ROWS,
                width / (double)STRESS_COLUMNS, height / (double)STRESS_ROWS, 0, 1};
            [encoder setViewport:area];
            unsigned view = (pose + 5 * row + 9 * col) % STRESS_POSES;
            [encoder setVertexBuffer:vertices[model] offset:view * geometry->vertex_count * sizeof(struct vertex) atIndex:0];
            [encoder setFragmentTexture:patterns[(row + 2 * col) % 3] atIndex:0];
            for (unsigned repeat = 0; repeat < STRESS_REPETITIONS; repeat++) {
                [encoder drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:geometry->index_count
                                     indexType:MTLIndexTypeUInt16 indexBuffer:indices[model] indexBufferOffset:0];
            }
        }
    }
}

#ifdef MESH_HEAVY_TRIAL
static void encode_stress_blend(id<MTLRenderCommandEncoder> encoder, id<MTLRenderPipelineState> pipeline,
                                id<MTLDepthStencilState> depthState, id<MTLBuffer> vertices,
                                id<MTLTexture> __strong *patterns, NSUInteger width, NSUInteger height,
                                unsigned alternate)
{
    [encoder setViewport:(MTLViewport){0, 0, width, height, 0, 1}];
    [encoder setRenderPipelineState:pipeline];
    [encoder setDepthStencilState:depthState];
    [encoder setVertexBuffer:vertices offset:0 atIndex:0];
    [encoder setBlendColorRed:0.06f green:0.06f blue:0.06f alpha:1.0f];
    for (unsigned pass = 0; pass < STRESS_BLEND_PASSES; pass++) {
        [encoder setFragmentTexture:patterns[(pass + alternate) % 2] atIndex:0];
        [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    }
}
#endif
