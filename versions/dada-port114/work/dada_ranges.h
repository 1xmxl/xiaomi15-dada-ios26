#pragma once
#define DADA_MAIN 0x8c0000000ULL
#define DADA_LENGTH 0x240000000ULL
#define DADA_L2 0x200000ULL
#define DADA_NR 4
struct dada_range { uint64_t pa, len; };
static const struct dada_range dada_whitelist[DADA_NR] = {
    {0x880000000ULL, 760ULL << 20}, {0x8b0000000ULL, 116ULL << 20},
    {0x8b7800000ULL, 28ULL << 20}, {0xe3800000ULL, 400ULL << 20}
};
/* A range must match a complete allocation, not just fall inside a DRAM span. */
static inline int dada_slot(struct dada_range r, unsigned mode)
{
    for (unsigned i = 0; i < DADA_NR; ++i)
        if ((mode == 2 || (mode == 1 && i < 3)) &&
            r.pa == dada_whitelist[i].pa && r.len == dada_whitelist[i].len)
            return (int)i;
    return -1;
}
