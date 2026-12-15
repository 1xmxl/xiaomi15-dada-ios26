
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdbool.h>
#define print(...) ((void)0)
#define EFI_ERROR(x) ((x)<0)
struct payload_info { const char *cmdline; const void *kernel; };
static const char *args;
static int parse_payload(struct payload_info *p,int v){p->cmdline=args;p->kernel=args;return !!args;}
static int starts_with(const char *s,const char *a){return !strncmp(s,a,strlen(a));}
static int stop_rc;
static int stop(void){return stop_rc;}
struct usb { int (*stop)(void); };
static struct usb dev={stop}, *USB;
int usb_connected;
int handoff(int have_cp,int usb_rx_queued){
int ram_run = 0;
			struct payload_info staged;
			if (!have_cp && !usb_rx_queued && USB != NULL && USB->stop != NULL &&
			    parse_payload(&staged, 0) && staged.kernel != NULL && staged.cmdline != NULL) {
				for (const char *c = staged.cmdline; *c; ++c) {
					if ((c == staged.cmdline || c[-1] == ' ') && starts_with(c, "core0_idle=2") &&
					    (c[12] == ' ' || c[12] == 0)) {
						if (!EFI_ERROR(USB->stop())) {
							USB = NULL;
							usb_connected = 0;
							ram_run = 1;
							print("dada92: RAM handoff, firmware USB stopped\n");
						} else {
							print("dada92: USB stop refused, keeping monitor\n");
						}
						break;
					}
				}
			}

return ram_run;}
static int sm8750,platform_dada,*PLAT=&platform_dada;
static int64_t feat,sfeat,rc;
static unsigned calls;
#define PSCI_FEATURES 1
#define PSCI_CPU_SUSPEND 2
#define PSCI_SET_SUSPEND_MODE 3
static int64_t psci_call(int f,int a,int b,int c){
 if(f==PSCI_FEATURES)return a==PSCI_CPU_SUSPEND?feat:sfeat;
 assert(f==PSCI_SET_SUSPEND_MODE);++calls;return rc;}
static uint64_t core0_find_gicr_pa(uint64_t t){return t==0?0x1000:0;}
static uint32_t core0_idle_requested;
static uint64_t core0_gicr_pa;
static int      core0_psci_feat_ok;
static int      loader_psci_osi_state;   /* 0=PC/untried, 1=OSI active, -1=denied/unsupported */
static int64_t  loader_psci_osi_rc = -1;

/* H1_CORE0_IDLE_PURE_START */
struct core0_idle_sm {
	uint32_t mode;            /* 0=WFE, 1=C4, 2=C4+OSI CL5 */
	uint32_t osi_active;      /* 1 if PSCI_SET_SUSPEND_MODE(1) succeeded pre-boot */
	uint32_t fallback;        /* 1 if tripped self-protection -> permanently legacy WFE */
	uint32_t cl5_disabled;    /* 1 if CL5 returned hard error (!= -3) */
	uint64_t stray_win_t0;    /* start tick of 1-second stray IRQ sliding window */
	uint32_t stray_in_win;    /* unexpected non-SGI2/non-PPI27 count in current window */
	uint64_t c4_ok, cl5_ok, sgi_wakes, tmr_wakes, psci_errs, stray_irqs;
	int64_t  last_err;
};

static inline uint64_t
core0_next_wake_tick_pure(uint64_t now, uint64_t last_pet, uint64_t freq, int wdt_on)
{
	uint64_t five_s;
	uint64_t margin;
	uint64_t target;

	if (freq == 0ULL) {
		freq = 19200000ULL;
	}
	five_s = 5ULL * freq;
	margin = freq / 100ULL;          /* +10 ms past 5 s so seconds_since(last_pet) >= 5 on first wake */
	if (wdt_on) {
		target = last_pet + five_s + margin;
		if (target <= now + (freq / 1000ULL)) {
			return 0ULL;         /* WDT pet already due (<1 ms): skip sleep and pet immediately */
		}
		if (target - now > five_s + margin) {
			target = now + five_s + margin;
		}
		return target;
	}
	return now + five_s + margin;
}

static inline uint32_t
core0_select_psci_state_pure(const struct core0_idle_sm *sm, uint32_t cluster0_xnu_idle, uint64_t budget_ticks,
    uint64_t freq)
{
	uint64_t min_cl5_ticks = (freq ? freq : 19200000ULL) / 100ULL; /* 10 ms (> 9.144 ms DTS CL5 residency) */

	if (sm->mode >= 2u && sm->osi_active != 0u && sm->cl5_disabled == 0u &&
	    cluster0_xnu_idle != 0u && budget_ticks >= min_cl5_ticks) {
		return 0x01000054u;      /* PSCI_STATE_CLUS_RET_PLL (Cluster 0 CL5) */
	}
	return 0x00000004u;              /* PSCI_STATE_CORE_RET (Core 0 C4) */
}

/*
 * Process PSCI_CPU_SUSPEND outcome on Core 0.
 * Returns: 0 = sleep succeeded (or CL5 -3 handled by retry C4), 1 = retry immediately with C4,
 *         -1 = fatal C4 error -> caller MUST disarm GIC/CNTV and fall back to legacy WFE.
 */
static inline int
core0_handle_psci_rc_pure(struct core0_idle_sm *sm, uint32_t req_state, int64_t rc)
{
	if (rc == 0) {
		if (req_state == 0x01000054u) {
			sm->cl5_ok++;
		} else {
			sm->c4_ok++;
		}
		return 0;
	}
	if (req_state == 0x01000054u) {
		if (rc == -3) {
			/* DEN0022D §5.4.2.2: benign OSI race with another cluster core waking -> single-shot C4 retry. */
			return 1;
		}
		/* Hard error (-1 NOT_SUPPORTED / -2 INVALID_PARAMETERS): disable Core 0 CL5, keep C4 alive. */
		sm->cl5_disabled = 1u;
		sm->psci_errs++;
		sm->last_err = rc;
		return 1;
	}
	sm->psci_errs++;
	sm->last_err = rc;
	sm->fallback = 1u;
	return -1;
}

/*
 * Account one acknowledged GICv3 INTID after PSCI_CPU_SUSPEND returns.
 * Returns 1 if stray IRQ storm (> 32/s) tripped fallback, else 0.
 */
static inline int
core0_account_irq_pure(struct core0_idle_sm *sm, uint32_t intid, uint64_t now, uint64_t freq)
{
	if (intid == 2u) {
		sm->sgi_wakes++;
		return 0;
	}
	if (intid == 27u) {
		sm->tmr_wakes++;
		return 0;
	}
	sm->stray_irqs++;
	if (freq == 0ULL) {
		freq = 19200000ULL;
	}
	if (sm->stray_win_t0 == 0ULL || now - sm->stray_win_t0 >= freq) {
		sm->stray_win_t0 = now;
		sm->stray_in_win = 1u;
	} else {
		sm->stray_in_win++;
	}
	if (sm->stray_in_win > 32u) {
		sm->fallback = 1u;
		return 1;
	}
	return 0;
}
static void
core0_idle_prepare(uint64_t this_mpidr, uint64_t kernel_mpidr)
{
	int64_t feat;

	core0_gicr_pa = 0;
	core0_psci_feat_ok = 0;
	if (PLAT != &platform_dada || kernel_mpidr == this_mpidr || core0_idle_requested == 0u) {
		return;
	}
	feat = psci_call(PSCI_FEATURES, PSCI_CPU_SUSPEND, 0, 0);
	if (feat < 0) {
		print("core0_idle: PSCI_CPU_SUSPEND unsupported (%d), falling back to WFE\n", (uint64_t)feat);
		return;
	}
	core0_gicr_pa = core0_find_gicr_pa(this_mpidr);
	if (core0_gicr_pa == 0) {
		print("core0_idle: failed to map/find GICR0 for MPIDR %x, falling back to WFE\n", this_mpidr);
		return;
	}
	core0_psci_feat_ok = 1;
	/*
	 * Pre-boot OSI mode activation (core0_idle=2): right now physical Core 0 is the ONLY online CPU
	 * in the SoC (all secondary cores 1..7 are PSCI_AFFINITY_OFF == 1), satisfying ARM DEN0022D §5.19.
	 */
	if (core0_idle_requested >= 2u && (feat & 1) != 0) {
		if (loader_psci_osi_state == 0) {
			int64_t sfeat = psci_call(PSCI_FEATURES, PSCI_SET_SUSPEND_MODE, 0, 0);

			if (sfeat >= 0) {
				loader_psci_osi_rc = psci_call(PSCI_SET_SUSPEND_MODE, 1, 0, 0);
				loader_psci_osi_state = (loader_psci_osi_rc == 0) ? 1 : -1;
			} else {
				loader_psci_osi_rc = sfeat;
				loader_psci_osi_state = -1;
			}
		}
	} else if (core0_idle_requested < 2u && loader_psci_osi_state == 1) {
		/* Resident loader switching back from mode 2 -> mode 0/1 between runs: restore PC mode cleanly. */
		if (psci_call(PSCI_SET_SUSPEND_MODE, 0, 0, 0) == 0) {
			loader_psci_osi_state = 0;
			loader_psci_osi_rc = 0;
		}
	}
	print("core0_idle: req=%d feat=%x gicr0=%x osi_state=%x osi_rc=%x\n",
	    (uint64_t)core0_idle_requested, (uint64_t)feat, core0_gicr_pa,
	    (uint64_t)(int64_t)loader_psci_osi_state, (uint64_t)loader_psci_osi_rc);
}

/*
 * v25: once the kernel is gone (all its cores CPU_OFF), put the firmware back into Platform-Coordinated
 * mode so whatever runs next (UEFI, another payload, a kernel started with core0_idle=0|1) never inherits
 * OSI. DEN0022D §5.19: DENIED while any other core is still on -- harmless, the state stays OSI and the
 * next core0_idle_prepare() retries.
 */
static void
core0_idle_restore_pc(const char *why)
{
	int64_t rc;

	if (loader_psci_osi_state != 1) {
		return;
	}
	rc = psci_call(PSCI_SET_SUSPEND_MODE, 0, 0, 0);
	if (rc == 0) {
		loader_psci_osi_state = 0;
		loader_psci_osi_rc = 0;
	}
	print("core0_idle: OSI -> PC after %s: rc=%x\n", why, (uint64_t)rc);
}


int main(void){
 for(int h=0;h<=1;h++)for(int q=0;q<=1;q++)for(int k=0;k<6;k++)for(int fail=0;fail<2;fail++){
  const char *a[]={NULL,"core0_idle=2","xcore0_idle=2","foo core0_idle=2 bar","core0_idle=20","core0_idle=1"};
  args=a[k];USB=&dev;stop_rc= -fail; usb_connected=1;
  int ok=!h&&!q&&!fail&&(k==1||k==3);
  assert(handoff(h,q)==ok);assert((USB==NULL)==ok);assert(usb_connected==!ok);
 }
 for(int m=0;m<=2;m++)for(int f=-1;f<=3;f++)for(int sf=-1;sf<=1;sf++)for(int r=-1;r<=0;r++){
  core0_idle_requested=m;feat=f;sfeat=sf;rc=r;calls=0;loader_psci_osi_state=0;
  core0_idle_prepare(0,0);assert(!calls);core0_idle_prepare(0,0x200);
  int request=m==2&&f>=0&&(f&1)&&sf>=0;
  assert(calls==request);assert((loader_psci_osi_state==1)==(request&&r==0));
  assert(core0_psci_feat_ok==(m&&f>=0));core0_idle_restore_pc("test");assert(loader_psci_osi_state!=1);
 }
 for(unsigned m=0;m<3;m++)for(unsigned o=0;o<2;o++)for(unsigned dis=0;dis<2;dis++)
 for(unsigned sibling=0;sibling<2;sibling++)for(unsigned us=0;us<20000;us++){
  struct core0_idle_sm st={.mode=m,.osi_active=o,.cl5_disabled=dis};
  uint32_t ret=core0_select_psci_state_pure(&st,sibling,us,1000000);
  assert(ret==((m==2&&o&&!dis&&sibling&&us>=10000)?0x01000054:4));
 }
 struct core0_idle_sm st={0};
 assert(core0_handle_psci_rc_pure(&st,0x01000054,-3)==1&&!st.cl5_disabled);
 assert(core0_handle_psci_rc_pure(&st,0x01000054,-2)==1&&st.cl5_disabled);
 assert(core0_handle_psci_rc_pure(&st,4,-1)==-1&&st.fallback);
 st=(struct core0_idle_sm){0};
 assert(!core0_account_irq_pure(&st,2,100,10000));assert(!core0_account_irq_pure(&st,27,100,10000));
 for(int i=0;i<32;i++)assert(!core0_account_irq_pure(&st,20,100+i,10000));
 assert(core0_account_irq_pure(&st,20,132,10000)&&st.fallback);
 assert(core0_next_wake_tick_pure(5010000,0,1000000,1)==0);
 puts("PASS USB handoff, OSI negotiation/restore, 480000 residency cases, PSCI fallback, IRQ and timer");
}
