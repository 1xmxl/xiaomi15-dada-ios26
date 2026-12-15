#pragma once

#include <stdint.h>
#include <stdio.h>
#include <string.h>

enum { COPY_WARMUP = 4, COPY_SAMPLES = 32 };
static const size_t copy_sizes[] = {4u << 20, 16u << 20, 64u << 20};

static void seed_copy(uint32_t *words, size_t bytes)
{
    uint32_t state = 0x93e1469b;
    for (size_t i = 0; i < bytes / sizeof(*words); ++i) {
        state = state * 1664525 + 1013904223;
        words[i] = state;
    }
}

static void stamp_copy(uint32_t *words, size_t bytes, unsigned sample)
{
    words[0] = 0x81235678u ^ sample;
    words[bytes / sizeof(*words) - 1] = ~words[0];
}

static int check_copy(const uint32_t *source, const uint32_t *target, size_t bytes, unsigned sample)
{
    size_t last = bytes / sizeof(*source) - 1;
    int valid = (source[0] == target[0] && source[last] == target[last]);
    if (sample == 0 || sample + 1 == COPY_SAMPLES + COPY_WARMUP)
        valid = valid && memcmp(source, target, bytes) == 0;
    if (!valid)
        fprintf(stderr, "GPU_COPY_FAIL bytes=%zu sample=%u\n", bytes, sample);
    return valid;
}
