/* Dada USB only. The linked kernel reserves twenty 4 KiB bootstrap pages.
 * Each of the identity and kernel mappings uses one L1 and one L2 per
 * intersected GiB. Count the entire window, including the unmapped prefix. */
#ifdef DADA_RAM_MAX
/* Keep the 64 MiB virtual offset inside the ninth L1 entry. */
#define DADA_TEST_WINDOW 0x23c000000ULL
#else
#define DADA_TEST_WINDOW 0x230000000ULL
#endif
static uint64_t dada_tables(uint64_t base, uint64_t bytes)
{
    return 1 + (((base & 0x3fffffffULL) + bytes + 0x3fffffffULL) >> 30);
}

static efi_status dada_claim(uint64_t base, uint64_t *size, int forced)
{
    uint64_t claim = base, available = *size;
    if (!forced && base == 0x8c0000000ULL && available == 0x240000000ULL &&
        DADA_TEST_WINDOW <= available && (DADA_TEST_WINDOW & 0x1ffffffULL) == 0 &&
        dada_tables(base,DADA_TEST_WINDOW) + dada_tables(KERNEL_VIRT_BASE,DADA_TEST_WINDOW) <= 20) {
        efi_status extended = BS->allocate_pages(AllocateAddress, EfiLoaderData,
            DADA_TEST_WINDOW >> 12, &claim);
        if (!EFI_ERROR(extended)) {
            *size = DADA_TEST_WINDOW;
            return extended;
        }
        print("dada106: extended window refused %x, retry original\n",extended);
    }
    if (available > MAX_MEM_SIZE) *size = MAX_MEM_SIZE;
    claim = base;
    return BS->allocate_pages(AllocateAddress,EfiLoaderData,*size >> 12,&claim);
}
