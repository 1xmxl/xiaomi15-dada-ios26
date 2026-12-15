#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define BLOCK_MAX_PARTS 160
struct loader_block_part {
	char name[36];
	uint32_t block_size;
	uint64_t blocks;
	uint64_t start_lba;            /* where it begins on its unit, in the unit's blocks */
	uint16_t unit;                 /* the unit it is on, its number among the units; 0xffff: not known */
	uint8_t lun;                   /* a unit's logical unit number as its device path says; 0xff: it does not */
	uint8_t flags;                 /* BLOCK_PART_UNIT */
	uint32_t reserved;
};

struct loader_block {
	uint64_t magic;
	uint32_t version, size;
	uint32_t parts, buffer_size;
	uint64_t buffer_pa;
	/*
	 * Which partition the loader will take writes for this run (its index plus one; 0: none) and
	 * from which of its blocks. They sit in what was padding, so the page is the size and the
	 * version it was and one phone goes on being shared: a loader built before writes existed
	 * leaves them zero, which is no write, and a kernel built before them leaves ask.op zero,
	 * which is a read.
	 */
	uint32_t write_part_plus_one;
	uint32_t write_reserved;
	uint64_t write_first;
	struct {
		volatile uint32_t request;
		uint32_t part;
		uint64_t lba, count;
		uint32_t op;                   /* BLOCK_OP_READ, BLOCK_OP_WRITE */
		uint32_t reserved;
	} ask __attribute__((aligned(128)));
	struct {
		volatile uint32_t answered;
		uint32_t reserved;
		int64_t status;
		uint64_t served, failed, bytes, ticks;
	} answer __attribute__((aligned(128)));
	struct loader_block_part part[BLOCK_MAX_PARTS] __attribute__((aligned(128)));
	/* the loader's offer of an area for this kernel's own transfer request list, and UEFI's list */
	struct {
		uint64_t hc_pa;
		uint64_t area_pa;
		uint32_t area_size, ucd_offset, ucd_size, slots;
		uint32_t uefi_utrlba, uefi_utrlbau;
	} native __attribute__((aligned(128)));
	struct {
		volatile uint32_t take_back;   /* the loader's: it takes the controller back, send nothing more */
		volatile uint32_t core0_idle_mode;
		volatile uint32_t core0_psci_state;
		volatile uint32_t core0_fallback;
		volatile uint64_t core0_c4_ok;
		volatile uint64_t core0_cl5_ok;
		volatile uint64_t core0_sgi_wakes;
		volatile uint64_t core0_tmr_wakes;
		volatile uint64_t core0_psci_errs;
		volatile uint64_t core0_stray_irqs;
		volatile int64_t  core0_last_err;
	} loader_native __attribute__((aligned(128)));
	struct {
		volatile uint32_t list_in;     /* this kernel's: its list is in */
		uint32_t switched_in, switched_out;
		volatile uint32_t cnr_at_switch;       /* UTRLCNR when its list went in (for the loader's take-back) */
		volatile uint32_t cluster0_xnu_idle;   /* v24 H1: 1 while all XNU Perf cores in Cluster 0 are in PSCI sleep */
		uint32_t reserved_k;
	} kernel_native __attribute__((aligned(128)));
};
struct rm_block_part {
	char name[36];
	uint32_t block_size;
	uint64_t blocks;
	uint64_t start_lba;            /* where it begins on its unit, in the unit's blocks (0 for a unit) */
	uint16_t unit;                 /* the unit it is on, its number among the units; 0xffff: not known */
	uint8_t lun;                   /* a unit's logical unit number as its device path says; 0xff: it does not */
	uint8_t flags;                 /* BLOCK_PART_UNIT */
	uint32_t reserved;
};

struct rm_block {
	/* written by the loader, once, before the kernel starts */
	uint64_t magic;
	uint32_t version, size;
	uint32_t parts, buffer_size;
	uint64_t buffer_pa;
	/*
	 * Which partition takes writes this run, as its index among part[] plus one (0: none), and
	 * from which of its blocks. They are here, in what was padding before ask, so that the page
	 * stays the size and the version it was: one phone is shared between working copies, and a
	 * kernel built before writes existed must go on reading through a loader built after them,
	 * and the other way about -- a kernel that does not know these fields leaves ask.op zero,
	 * which is a read, and a loader that does not know them leaves these zero, which is no write.
	 */
	uint32_t write_part_plus_one;
	uint32_t write_reserved;
	uint64_t write_first;
	uint64_t write_end;            /* exclusive upper bound in partition blocks (0: legacy darwin unbounded) */
	/* written by the kernel: what it wants, then request is advanced */
	struct {
		volatile uint32_t request;
		uint32_t part;
		uint64_t lba, count;           /* in the partition's own blocks */
		uint32_t op;                   /* BLOCK_OP_READ, BLOCK_OP_WRITE */
		uint32_t reserved;
	} ask __attribute__((aligned(128)));
	/* written by the loader: answered becomes request when the data is in the buffer */
	struct {
		volatile uint32_t answered;
		uint32_t reserved;
		int64_t status;                /* the EFI status of the read, 0 when it went well */
		uint64_t served, failed, bytes, ticks;
	} answer __attribute__((aligned(128)));
	struct rm_block_part part[BLOCK_MAX_PARTS] __attribute__((aligned(128)));
	/*
	 * Written by the loader before the kernel starts, with ufs_native= on the command line: where
	 * the kernel may put a transfer request list of its own into the UFS host controller for the
	 * run (hc_area, below), and UEFI's, which the loader puts back. hc_pa 0: it may not.
	 */
	struct {
		uint64_t hc_pa;                /* the controller's registers */
		uint64_t area_pa;              /* the list (1 KB, at the start) and command descriptors */
		uint32_t area_size, ucd_offset, ucd_size, slots;
		uint32_t uefi_utrlba, uefi_utrlbau;
	} native __attribute__((aligned(128)));
	/* written by the loader during a run: it takes the controller back (a hung kernel); send nothing more */
	struct {
		volatile uint32_t take_back;
		volatile uint32_t core0_idle_mode;     /* 0=legacy WFE, 1=Core 0 PSCI C4, 2=Core 0 PSCI C4 + OSI CL5 */
		volatile uint32_t core0_psci_state;    /* 0=active/WFE, 1=Core 0 parked in PSCI_CPU_SUSPEND */
		volatile uint32_t core0_fallback;      /* 1 if Core 0 tripped self-protection fallback to legacy WFE */
		volatile uint64_t core0_c4_ok;         /* Core 0 PSCI C4 retention entries */
		volatile uint64_t core0_cl5_ok;        /* Core 0 PSCI CL5 entries (mode 2) */
		volatile uint64_t core0_sgi_wakes;     /* SGI 2 wakeups (UFS / return) */
		volatile uint64_t core0_tmr_wakes;     /* CNTV PPI 27 timer wakeups (5 s WDT / heartbeat) */
		volatile uint64_t core0_psci_errs;     /* PSCI_CPU_SUSPEND errors on Core 0 */
		volatile uint64_t core0_stray_irqs;    /* unexpected non-SGI2/non-PPI27 IAR hits on Core 0 */
		volatile int64_t  core0_last_err;      /* last PSCI error code on Core 0 */
	} loader_native __attribute__((aligned(128)));
	/* written by the kernel: its list is in the controller (for the loader's log) */
	struct {
		volatile uint32_t list_in;
		uint32_t switched_in, switched_out;
		volatile uint32_t cnr_at_switch;       /* UTRLCNR when the kernel's list went in */
		volatile uint32_t cluster0_xnu_idle;   /* 1 while all XNU Perf cores in Cluster 0 are in PSCI sleep */
		uint32_t reserved_k;
	} kernel_native __attribute__((aligned(128)));
};
struct old_block_part {
	char name[36];
	uint32_t block_size;
	uint64_t blocks;
	uint64_t start_lba;            /* where it begins on its unit, in the unit's blocks */
	uint16_t unit;                 /* the unit it is on, its number among the units; 0xffff: not known */
	uint8_t lun;                   /* a unit's logical unit number as its device path says; 0xff: it does not */
	uint8_t flags;                 /* BLOCK_PART_UNIT */
	uint32_t reserved;
};

struct old_block {
	uint64_t magic;
	uint32_t version, size;
	uint32_t parts, buffer_size;
	uint64_t buffer_pa;
	/*
	 * Which partition the loader will take writes for this run (its index plus one; 0: none) and
	 * from which of its blocks. They sit in what was padding, so the page is the size and the
	 * version it was and one phone goes on being shared: a loader built before writes existed
	 * leaves them zero, which is no write, and a kernel built before them leaves ask.op zero,
	 * which is a read.
	 */
	uint32_t write_part_plus_one;
	uint32_t write_reserved;
	uint64_t write_first;
	struct {
		volatile uint32_t request;
		uint32_t part;
		uint64_t lba, count;
		uint32_t op;                   /* BLOCK_OP_READ, BLOCK_OP_WRITE */
		uint32_t reserved;
	} ask __attribute__((aligned(128)));
	struct {
		volatile uint32_t answered;
		uint32_t reserved;
		int64_t status;
		uint64_t served, failed, bytes, ticks;
	} answer __attribute__((aligned(128)));
	struct old_block_part part[BLOCK_MAX_PARTS] __attribute__((aligned(128)));
	/* the loader's offer of an area for this kernel's own transfer request list, and UEFI's list */
	struct {
		uint64_t hc_pa;
		uint64_t area_pa;
		uint32_t area_size, ucd_offset, ucd_size, slots;
		uint32_t uefi_utrlba, uefi_utrlbau;
	} native __attribute__((aligned(128)));
	struct {
		volatile uint32_t take_back;   /* the loader's: it takes the controller back, send nothing more */
	} loader_native __attribute__((aligned(128)));
	struct {
		volatile uint32_t list_in;     /* this kernel's: its list is in */
		uint32_t switched_in, switched_out;
		volatile uint32_t cnr_at_switch;       /* UTRLCNR when its list went in (for the loader's take-back) */
	} kernel_native __attribute__((aligned(128)));
};
static volatile struct loader_block *ufs_page;
/* The old loader also uses v3 but leaves these lines padded. Require a positive capability. */
static uint32_t core0_idle_cap;
_Static_assert(__builtin_offsetof(struct loader_block, kernel_native) -
    __builtin_offsetof(struct loader_block, loader_native) == 128, "mailbox offsets");
_Static_assert(sizeof(struct loader_block) == __builtin_offsetof(struct loader_block, kernel_native) + 128, "mailbox size");
static inline bool
core0_has_idle_mailbox(void)
{
	return __atomic_load_n(&core0_idle_cap, __ATOMIC_ACQUIRE) != 0u && ufs_page != NULL;
}
bool redwood_ufs_core0_is_suspended(void);
bool
redwood_ufs_core0_is_suspended(void)
{
	return core0_has_idle_mailbox() && ufs_page->loader_native.core0_psci_state != 0u;
}

void redwood_ufs_set_c0_xnu_idle(uint32_t idle);
void
redwood_ufs_set_c0_xnu_idle(uint32_t idle)
{
	if (core0_has_idle_mailbox()) {
		ufs_page->kernel_native.cluster0_xnu_idle = idle;
		__atomic_thread_fence(__ATOMIC_RELEASE);
	}
}

void redwood_ufs_core0_stats(uint32_t *mode, uint32_t *fb, uint64_t *c4, uint64_t *cl5,
    uint64_t *sgi, uint64_t *tmr, uint64_t *err, uint64_t *stray, int64_t *last_err);
void
redwood_ufs_core0_stats(uint32_t *mode, uint32_t *fb, uint64_t *c4, uint64_t *cl5,
    uint64_t *sgi, uint64_t *tmr, uint64_t *err, uint64_t *stray, int64_t *last_err)
{
	if (!core0_has_idle_mailbox()) {
		if (mode) *mode = 0u;
		if (fb) *fb = 0u;
		if (c4) *c4 = 0ULL;
		if (cl5) *cl5 = 0ULL;
		if (sgi) *sgi = 0ULL;
		if (tmr) *tmr = 0ULL;
		if (err) *err = 0ULL;
		if (stray) *stray = 0ULL;
		if (last_err) *last_err = 0;
		return;
	}
	if (mode) *mode = ufs_page->loader_native.core0_idle_mode;
	if (fb) *fb = ufs_page->loader_native.core0_fallback;
	if (c4) *c4 = ufs_page->loader_native.core0_c4_ok;
	if (cl5) *cl5 = ufs_page->loader_native.core0_cl5_ok;
	if (sgi) *sgi = ufs_page->loader_native.core0_sgi_wakes;
	if (tmr) *tmr = ufs_page->loader_native.core0_tmr_wakes;
	if (err) *err = ufs_page->loader_native.core0_psci_errs;
	if (stray) *stray = ufs_page->loader_native.core0_stray_irqs;
	if (last_err) *last_err = ufs_page->loader_native.core0_last_err;
}

_Static_assert(sizeof(struct loader_block)==sizeof(struct old_block),"size");
_Static_assert(offsetof(struct loader_block,ask)==offsetof(struct old_block,ask),"ask");
_Static_assert(offsetof(struct loader_block,answer)==offsetof(struct old_block,answer),"answer");
_Static_assert(offsetof(struct loader_block,part)==offsetof(struct old_block,part),"part");
_Static_assert(offsetof(struct loader_block,native)==offsetof(struct old_block,native),"native");
_Static_assert(offsetof(struct loader_block,loader_native.take_back)==offsetof(struct old_block,loader_native.take_back),"loader_native.take_back");
_Static_assert(offsetof(struct loader_block,kernel_native.list_in)==offsetof(struct old_block,kernel_native.list_in),"kernel_native.list_in");
_Static_assert(offsetof(struct loader_block,kernel_native.cnr_at_switch)==offsetof(struct old_block,kernel_native.cnr_at_switch),"kernel_native.cnr_at_switch");

_Static_assert(sizeof(struct loader_block)==sizeof(struct rm_block),"size");
_Static_assert(offsetof(struct loader_block,ask)==offsetof(struct rm_block,ask),"ask");
_Static_assert(offsetof(struct loader_block,answer)==offsetof(struct rm_block,answer),"answer");
_Static_assert(offsetof(struct loader_block,part)==offsetof(struct rm_block,part),"part");
_Static_assert(offsetof(struct loader_block,native)==offsetof(struct rm_block,native),"native");
_Static_assert(offsetof(struct loader_block,loader_native.take_back)==offsetof(struct rm_block,loader_native.take_back),"loader_native.take_back");
_Static_assert(offsetof(struct loader_block,kernel_native.list_in)==offsetof(struct rm_block,kernel_native.list_in),"kernel_native.list_in");
_Static_assert(offsetof(struct loader_block,kernel_native.cnr_at_switch)==offsetof(struct rm_block,kernel_native.cnr_at_switch),"kernel_native.cnr_at_switch");
_Static_assert(offsetof(struct loader_block,loader_native.core0_idle_mode)==offsetof(struct rm_block,loader_native.core0_idle_mode),"loader_native.core0_idle_mode");
_Static_assert(offsetof(struct loader_block,loader_native.core0_psci_state)==offsetof(struct rm_block,loader_native.core0_psci_state),"loader_native.core0_psci_state");
_Static_assert(offsetof(struct loader_block,loader_native.core0_last_err)==offsetof(struct rm_block,loader_native.core0_last_err),"loader_native.core0_last_err");
_Static_assert(offsetof(struct loader_block,kernel_native.cluster0_xnu_idle)==offsetof(struct rm_block,kernel_native.cluster0_xnu_idle),"kernel_native.cluster0_xnu_idle");

int main(){
 struct loader_block page={0}, before;
 ufs_page=&page;
 page.loader_native.core0_psci_state=1;page.loader_native.core0_idle_mode=2;page.loader_native.core0_c4_ok=42;
 before=page;
 uint32_t mode=99;uint64_t c4=33;
 for(int cap=0;cap<3;cap++) {
  core0_idle_cap=cap;
  redwood_ufs_set_c0_xnu_idle(1);
  assert(page.kernel_native.cluster0_xnu_idle==(cap!=0));
  assert(redwood_ufs_core0_is_suspended()==(cap!=0));
  redwood_ufs_core0_stats(&mode,NULL,&c4,NULL,NULL,NULL,NULL,NULL,NULL);
  assert(mode==(cap?2:0)&&c4==(cap?42:0));
  redwood_ufs_set_c0_xnu_idle(0);
  assert(!memcmp(&before,&page,sizeof(page)));
 }
 ufs_page=NULL;redwood_ufs_set_c0_xnu_idle(1);assert(!redwood_ufs_core0_is_suspended());
 printf("PASS old/donor/candidate ABI %zu, capability absent/present, null, telemetry and idle vote\n",sizeof(page));
}
