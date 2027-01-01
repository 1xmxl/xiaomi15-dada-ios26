#include "dada_memory.h"
SECURITY_READ_ONLY_LATE(struct dada_managed) pmap_extra_ram[DADA_NR];
SECURITY_READ_ONLY_LATE(unsigned int) pmap_extra_count;
SECURITY_READ_ONLY_LATE(uint64_t) pmap_extra_ram_bytes;
extern ppnum_t pmap_first_pnum;
unsigned dada_diag110;
uint64_t dada_main110, dada_size110;
static void
arm_vm_parse_extra_ram(void)
{
    DTEntry chosen;
    (void)PE_parse_boot_argn("cputop",&dada_diag110,sizeof(dada_diag110));
    if (dada_diag110) { dada_main110=gPhysBase; dada_size110=mem_size; }
    unsigned int size = 0, mode = 0, used = 0;
    const void *data = NULL;
    if (!PE_parse_boot_argn("xram", &mode, sizeof(mode)) || !mode ||
        SecureDTLookupEntry(NULL, "/chosen", &chosen) != kSuccess ||
        SecureDTGetProperty(chosen, "extra-ram-ranges", &data, &size) != kSuccess) return;
    if (gPhysBase != DADA_MAIN || mem_size != DADA_LENGTH - (1ULL << 20) ||
        size > DADA_NR * sizeof(struct dada_range) || size % sizeof(struct dada_range))
        panic("dada: invalid extra RAM layout");
    for (unsigned i = 0; i < size / sizeof(struct dada_range); ++i) {
        struct dada_range r;
        __builtin_memcpy(&r, (const char *)data + i * sizeof(r), sizeof(r));
        int slot = dada_slot(r, mode);
        if (slot < 0 || (used & (1u << slot)) || (r.pa | r.len) & (DADA_L2 - 1) ||
            atop(r.pa) < pmap_first_pnum) panic("dada: bad extra RAM range");
        used |= 1u << slot;
        pmap_extra_ram[pmap_extra_count++] = (struct dada_managed){
            r.pa, r.len, (unsigned int)atop(mem_size + pmap_extra_ram_bytes) };
        pmap_extra_ram_bytes += r.len;
    }
}
static void
arm_vm_map_extra_physmap_range(ptov_table_entry *tbl)
{
    for (unsigned i = 0; i < pmap_extra_count; ++i) {
        const struct dada_managed *r = &pmap_extra_ram[i];
        if (!ptov_index || ptov_index >= PTOV_TABLE_SIZE || ARM_TT_TWIG_SIZE != DADA_L2)
            panic("dada: extra RAM requires 2MiB blocks");
        vm_offset_t va = (tbl[ptov_index-1].va + tbl[ptov_index-1].len + DADA_L2-1) & ~(DADA_L2-1);
        if (va > physmap_end || r->len > physmap_end - va || (va & (DADA_L2-1)))
            panic("dada: physmap overflow");
        tbl[ptov_index++] = (ptov_table_entry){ .pa = r->pa, .va = va, .len = r->len };
        for (uint64_t off = 0; off < r->len; off += DADA_L2) {
            tt_entry_t *tte = arm_kva_to_tte(va + off);
            uint64_t pa = r->pa + off;
            if (*tte || (pa & ARM_TTE_BLOCK_L2_MASK) != pa) panic("dada: L2 collision");
            tt_entry_t t = pa | ARM_TTE_TYPE_BLOCK | ARM_TTE_VALID | ARM_TTE_BLOCK_AF |
                ARM_TTE_BLOCK_NX | ARM_TTE_BLOCK_PNX | ARM_TTE_BLOCK_AP(AP_RWNA) |
                ARM_TTE_BLOCK_SH(SH_OUTER_MEMORY) | ARM_TTE_BLOCK_ATTRINDX(CACHE_ATTRINDX_WRITEBACK);
#if __ARM_KERNEL_PROTECT__
            t |= ARM_TTE_BLOCK_NG;
#endif
            *tte = t;
        }
    }
}
static void
dada_release_extra_pages(void)
{
    /* machine_lockdown runs once, after bootstrap and before vm_init_before_launchd. */
    static unsigned started;
    if (__atomic_exchange_n(&started,1,__ATOMIC_RELAXED)) panic("dada: duplicate extra release");
    unsigned released = 0;
    for (unsigned i = 0; i < pmap_extra_count; ++i) {
        const struct dada_managed *r = &pmap_extra_ram[i];
        for (uint64_t pa = r->pa; pa < r->pa + r->len; pa += PAGE_SIZE) {
            ppnum_t pn = (ppnum_t)atop(pa);
            if (pn < pmap_first_pnum || pn >= vm_pages_first_pnum ||
                kvtophys(phystokv(pa)) != pa) panic("dada: invalid extra page");
            vm_page_create_canonical(pn);
            ++released;
        }
        if (dada_diag110) printf("D110 RAM slot=%u pages=%u base_pai=%u\n",
            i,(unsigned)(r->len/PAGE_SIZE),r->base_pai);
    }
    if ((pmap_extra_ram_bytes & PAGE_MASK) || released != atop_64(pmap_extra_ram_bytes))
        panic("dada: extra page accounting mismatch");
    if (!released) return;
    vm_page_lockspin_queues();
    unsigned wired = vm_page_wire_count, initial = vm_page_wire_count_initial;
    if (vm_page_wire_count_on_boot || wired < released || initial < released ||
        initial - released < vm_page_stolen_count) {
        vm_page_unlock_queues();
        panic("dada: invalid bootstrap wire count");
    }
    vm_page_wire_count -= released;
    vm_page_wire_count_initial -= released;
    vm_page_unlock_queues();
    if (dada_diag110) printf("D115 RAM released=%u wire=%u->%u initial=%u->%u\n",
        released,wired,wired-released,initial,initial-released);
    if (pmap_extra_count) printf("D108 RAM %u ranges +%llu MiB\n", pmap_extra_count,
        (unsigned long long)(pmap_extra_ram_bytes >> 20));
}
