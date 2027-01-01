#pragma once
#include "dada_ranges.h"
struct dada_managed { uint64_t pa, len; unsigned int base_pai; };
extern struct dada_managed pmap_extra_ram[DADA_NR];
extern unsigned int pmap_extra_count;
extern uint64_t pmap_extra_ram_bytes;
static inline const struct dada_managed *dada_lookup(uint64_t pa)
{
    for (unsigned int i = 0; i < pmap_extra_count; ++i) {
        const struct dada_managed *r = &pmap_extra_ram[i];
        if (pa - r->pa < r->len) return r;
    }
    return NULL;
}
extern unsigned long gPhysBase, gPhysSize;
static inline int arm_is_physmem(uint64_t pa)
{
    return pa - gPhysBase < gPhysSize || dada_lookup(pa) != NULL;
}
static inline unsigned int dada_index(uint64_t pa, uint64_t first, uint64_t last)
{
    if (pa - first < last - first) return (unsigned int)atop(pa - first);
    const struct dada_managed *r = dada_lookup(pa);
    if (!r) panic("dada: invalid PA 0x%llx", (unsigned long long)pa);
    return r->base_pai + (unsigned int)atop(pa - r->pa);
}
static inline uint64_t dada_inverse(unsigned int pai, uint64_t first, uint64_t last)
{
    if (pai < atop(last - first)) return first + ptoa((uint64_t)pai);
    for (unsigned i = 0; i < pmap_extra_count; ++i) {
        const struct dada_managed *r = &pmap_extra_ram[i];
        if (pai - r->base_pai < atop(r->len))
            return r->pa + ptoa((uint64_t)(pai - r->base_pai));
    }
    panic("dada: invalid PAI %u", pai);
}
