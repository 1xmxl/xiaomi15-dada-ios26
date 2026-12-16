#include <kern/assert.h>
#include <kern/debug.h>
#include <machine/static_if.h>
#include <stdint.h>
STATIC_IF_KEY_DEFINE_TRUE(mach_assert);
void __attribute__((noreturn)) xnu_vs_xnu_panic_test(void) { panic("xnu_vs_xnu_panic_test disabled in v64"); }
void __attribute__((noreturn)) stack_overflow_panic_test(void) { panic("stack_overflow_panic_test disabled in v64"); }
void zone_leaks_scan(uintptr_t *instances __unused, uint32_t count __unused, uint32_t zoneSize __unused, uint32_t *found) { if (found) *found=0; }
