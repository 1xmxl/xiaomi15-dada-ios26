#include "dada_ranges.h"
#define DADA_TEST_WINDOW DADA_LENGTH
static uint64_t dada_tables(uint64_t base, uint64_t bytes)
{
    return 1 + (((base & 0x3fffffffULL) + bytes + 0x3fffffffULL) >> 30);
}

static efi_status dada_claim(uint64_t base, uint64_t *size, int forced)
{
    uint64_t claim = base, available = *size;
    if (!forced && base == 0x8c0000000ULL && available == 0x240000000ULL &&
        DADA_TEST_WINDOW <= available && (DADA_TEST_WINDOW & 0x1ffffffULL) == 0 &&
        dada_tables(base,DADA_TEST_WINDOW) + dada_tables(KERNEL_VIRT_BASE,DADA_TEST_WINDOW) <= 32) {
        efi_status extended = BS->allocate_pages(AllocateAddress, EfiLoaderData,
            DADA_TEST_WINDOW >> 12, &claim);
        if (!EFI_ERROR(extended)) {
            *size = DADA_TEST_WINDOW;
            return extended;
        }
        print("dada108: extended window refused %x, retry original\n",extended);
    }
    if (available > MAX_MEM_SIZE) *size = MAX_MEM_SIZE;
    claim = base;
    return BS->allocate_pages(AllocateAddress,EfiLoaderData,*size >> 12,&claim);
}
/* AllocateAddress verifies live availability; static limits only restrict the candidates.
 * Low DMA is claimed first. Publish successful claims only, in whitelist order. */
static unsigned dada_extra(unsigned mode, uint64_t base, uint64_t length,
                           uint64_t dma, uint64_t dma_size, struct dada_range *out, uint64_t *lowest)
{
    unsigned n = 0;
    if (base != DADA_MAIN || length != DADA_LENGTH) return 0;
    for (unsigned i = 0; i < DADA_NR; ++i) {
        struct dada_range r = dada_whitelist[i];
        if (dada_slot(r, mode) < 0) continue;
        if (dma && (dma_size > ~0ULL-dma || (dma < r.pa+r.len && r.pa < dma+dma_size))) continue;
        uint64_t addr = r.pa;
        efi_status st = BS->allocate_pages(AllocateAddress,EfiLoaderData,r.len>>12,&addr);
        if (EFI_ERROR(st) || addr != r.pa) {
            print("dada108: skip extra %x status %x\n", r.pa, st);
            continue;
        }
        if (*lowest > r.pa) *lowest = r.pa;
        out[n++] = r;
        print("dada108: extra %x size %x\n",r.pa,r.len);
    }
    return n;
}
