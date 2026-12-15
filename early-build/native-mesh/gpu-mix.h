#pragma once

#include "gpu-copy.h"

enum { MIX_WORDS = 65536, MIX_LOCAL_SIZE = 64 };
static const unsigned mix_rounds[] = { 8, 128 };

static uint32_t mix_word(uint32_t word, unsigned rounds)
{
    for (unsigned round = 0; round < rounds; ++round) {
        word ^= word >> 16;
        word *= 2146121005u;
        word ^= word >> 15;
        word += round;
    }
    return word;
}

static int check_mix(const uint32_t *input, const uint32_t *output, unsigned rounds, unsigned sample)
{
    size_t step = sample == 0 || sample + 1 == COPY_WARMUP + COPY_SAMPLES ? 1 : MIX_WORDS - 1;
    for (size_t i = 0; i < MIX_WORDS; i += step) {
        uint32_t expected = mix_word(input[i], rounds);
        if (output[i] != expected) {
            printf("GPU_COMPUTE_FAIL rounds=%u sample=%u word=%zu got=0x%08x expected=0x%08x\n",
                   rounds, sample, i, output[i], expected);
            return 0;
        }
    }
    return 1;
}
