#pragma once

#include <stdint.h>

enum { WIDTH = 1280, HEIGHT = 720, TEXELS = 64, CUBES = 16, VERTICES = 8 };

static const uint16_t indices[] = {
    0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6,
    0, 4, 5, 0, 5, 1, 1, 5, 6, 1, 6, 2,
    2, 6, 7, 2, 7, 3, 3, 7, 4, 3, 4, 0,
};
static const uint32_t dark = 0xff1858b0, bright = 0xffb0d830;
static const uint32_t occluded = 0xff151ce8;

struct vertex { float x, y, z, w; };

static void make_mesh(struct vertex mesh[2][CUBES][VERTICES])
{
    static const int corners[VERTICES][3] = {
        {-1,-1,-1}, {1,-1,-1}, {1,1,-1}, {-1,1,-1},
        {-1,-1,1}, {1,-1,1}, {1,1,1}, {-1,1,1},
    };
    for (unsigned cube = 0; cube < CUBES; cube++) {
        float cx = -0.75f + 0.5f * (cube % 4);
        float cy = -0.75f + 0.5f * (cube / 4);
        for (unsigned i = 0; i < VERTICES; i++) {
            float x = corners[i][0], y = corners[i][1], z = corners[i][2];
            struct vertex near = {
                cx + 0.137f * x + 0.047f * z,
                cy + 0.152f * y + 0.048f * x - 0.036f * z,
                0.28f + 0.057f * z - 0.021f * y, 1.0f,
            };
            mesh[0][cube][i] = near;
            near.z += 0.49f;
            mesh[1][cube][i] = near;
        }
    }
}
