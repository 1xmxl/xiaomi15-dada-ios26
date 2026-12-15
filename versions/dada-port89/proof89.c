#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
#define MAX(a,b) ((a)>(b)?(a):(b))
static const char *device;
static bool matches_chip;
const char *hakios_soc_device(void){return device;}
bool hakios_soc_is_sm8750(void){return matches_chip;}
static bool
dada_uses_rm_governor(void)
{
	const char *dev = hakios_soc_device();

	return dev != NULL && (strcmp(dev, "nx789j") == 0 ||
	    (strcmp(dev, "dada") == 0 && hakios_soc_is_sm8750()));
}

/* ---- Pure v58-w6 NX789J DDR cmdline-diet default helper (host-testable, FP_ARITH=0) ---------- */
#define NX789J_DDR_DEF_ACTIVE_IB        0x2000u
#define NX789J_DDR_DEF_IDLE_IB          0x600u
#define NX789J_DDR_DEF_DARK_IB          0x200u

static inline uint32_t
dada_cpu_stage_resolve(bool has_arg, uint32_t arg_stage, bool nx789j)
{
	return has_arg ? arg_stage : (nx789j ? 3u : 0u);
}

static inline uint32_t
dada_cpu_ddr_boot_ib(bool nx789j, bool memlat_on, bool active_explicit, uint32_t active_arg)
{
	if (!active_explicit && memlat_on) {
		return 0u;
	}
	return active_explicit ? active_arg : (nx789j ? NX789J_DDR_DEF_ACTIVE_IB : 0x1000u);
}

static inline void
dada_cpu_ddr_gov_resolve(bool nx789j, bool wifi_on,
    bool active_explicit, uint32_t active_arg,
    bool idle_explicit, uint32_t idle_arg,
    bool dark_explicit, uint32_t dark_arg,
    uint32_t *active_out, uint32_t *idle_out, uint32_t *dark_out, bool *dynamic_out)
{
	uint32_t act = active_explicit ? active_arg : (nx789j ? NX789J_DDR_DEF_ACTIVE_IB : 0x1000u);
	uint32_t idl = idle_explicit ? idle_arg : (nx789j ? NX789J_DDR_DEF_IDLE_IB : 0x200u);
	uint32_t drk = dark_explicit ? dark_arg : (nx789j ? NX789J_DDR_DEF_DARK_IB : 0x400u);
	bool idle_en = idle_explicit || nx789j;

	if (wifi_on && idle_en && idl < 0x600u) {
		idl = 0x600u;           /* keep PCIe/Wi-Fi DMA floor safe */
	}
	*active_out = act;
	*idle_out = idl;
	*dark_out = drk;
	*dynamic_out = (!wifi_on || idle_en) && act != 0u && idl < act;
}
struct dada_cpu_profile_cfg {
	uint32_t perf_max_khz;
	uint32_t prime_max_khz;
	int32_t  cpu_hot_dc;
	int32_t  cpu_cool_dc;
	int32_t  cpu_too_hot_dc;
};

static void
dada_cpu_profile_params(int profile, uint32_t boot_max_khz, uint32_t override_perf_khz,
    uint32_t override_prime_khz, int32_t base_hot_dc, int32_t base_cool_dc,
    int32_t base_too_hot_dc, bool split_therm, struct dada_cpu_profile_cfg *out)
{
	int32_t def_hot = split_therm ? (base_hot_dc + 100) : base_hot_dc;
	int32_t def_cool = split_therm ? (base_cool_dc + 100) : base_cool_dc;
	int32_t def_too = split_therm ? (base_too_hot_dc + 100) : base_too_hot_dc;

	if (profile == 2) {
		/* Gaming / active-cooled sustained ceiling (pairs with RedMagic fan; 18 C under SM8750 DT 120 C) */
		out->perf_max_khz = 3532800u;
		out->prime_max_khz = 4089600u;
		out->cpu_hot_dc = MAX(def_hot, 950);
		out->cpu_cool_dc = MAX(def_cool, 870);
		out->cpu_too_hot_dc = MAX(def_too, 1020);
	} else if (profile == 1) {
		/* Performance ceiling (snappy UI / heavy apps) */
		out->perf_max_khz = 3072000u;
		out->prime_max_khz = 3532800u;
		out->cpu_hot_dc = MAX(def_hot, 900);
		out->cpu_cool_dc = MAX(def_cool, 830);
		out->cpu_too_hot_dc = MAX(def_too, 980);
	} else {
		/* Balanced (default): 100% preserves existing boot_max_khz & thermal envelope */
		out->perf_max_khz = boot_max_khz;
		out->prime_max_khz = boot_max_khz;
		out->cpu_hot_dc = def_hot;
		out->cpu_cool_dc = def_cool;
		out->cpu_too_hot_dc = def_too;
	}
	if (override_perf_khz != 0u) {
		out->perf_max_khz = override_perf_khz;
	}
	if (override_prime_khz != 0u) {
		out->prime_max_khz = override_prime_khz;
	}
}

#define DADA_THERM_CRIT_HALVE_DC_W52    1150    /* >=115.0 C true critical (10 C under SM8750 DT 125 C critical) halves cap */

/*
 * Wave-52 SM8750 cross-domain emergency backstop (tenths of a degree):
 *   - Legacy trial-56 hardcoded any_too_hot=950 (95.0 C), which on 3nm Oryon Prime (stock SM8750
 *     DT passive 120 C / critical 125 C / HW reset 130 C + CPUCP LMh) fired during normal 4.09/4.32 GHz
 *     bursts when tsens1-4 (s104) spiked 95-103.5 C for 100 ms, needlessly halving cold 55 C Perf cores
 *     to 1.78 GHz and cold 50 C GPU to 525 MHz for ~1 full second.
 *   - Respects explicit dadaanyhot= boot-arg and non-NX789J legacy default unchanged.
 */
static inline int32_t
dada_any_too_hot_dc_w52(bool nx789j, bool explicit_arg, int32_t base_any_too_hot, int profile, int fan_duty)
{
	if (!nx789j || explicit_arg) {
		return base_any_too_hot;
	}
	if (profile == 2 || fan_duty >= 40) {
		return 1120; /* 112.0 C: 13 C under SM8750 critical, 18 C under HW reset */
	}
	if (profile == 1) {
		return 1080; /* 108.0 C passive Performance backstop */
	}
	return 1050; /* 105.0 C Balanced backstop */
}

/*
 * Wave-52 smooth per-domain CPU thermal ceiling controller (replaces 95 C nuclear halving):
 *   - Uses per-domain TSENS (tsens0 1-14 for Perf, tsens1 1-6 for Prime) so a single localized
 *     Prime die hotspot never cripples cold Perf cores unless the true emergency backstop fires.
 *   - Smooth proportional step-down (-1 OPP over hot, -2 OPPs over too_hot, halve only >=115 C)
 *     and fast 2x recovery (+2 OPPs/tick when cooled >=8 C below cool_dc) eliminate the 1-second
 *     post-spike frequency trough while keeping battery thermal L1/L2/L3 safety supreme.
 */
static inline uint32_t
dada_cpu_thermal_step_cap_w52(bool nx789j, bool therm_split, int profile, int fan_duty,
    uint32_t domain, int32_t dom_temp_dc, int32_t soc_temp_dc,
    int32_t base_hot_dc, int32_t base_cool_dc, int32_t base_too_hot_dc, int32_t any_too_hot_dc,
    uint32_t cur_cap, uint32_t top_sustained)
{
	(void)domain;
	int32_t h = base_hot_dc;
	int32_t k = base_cool_dc;
	int32_t th = base_too_hot_dc;

	if (nx789j && therm_split) {
		if (profile == 2) {
			if (fan_duty >= 40) {
				h = MAX(h, 1030);
				k = MAX(k, 940);
				th = MAX(th, 1100);
			} else {
				h = MAX(h, 990);
				k = MAX(k, 900);
				th = MAX(th, 1070);
			}
		} else if (profile == 1) {
			if (fan_duty >= 40) {
				h = MAX(h, 1000);
				k = MAX(k, 910);
				th = MAX(th, 1080);
			} else {
				h = MAX(h, 950);
				k = MAX(k, 860);
				th = MAX(th, 1040);
			}
		}
	}

	bool valid_dom = (dom_temp_dc > -2000 && dom_temp_dc < 1500);
	bool valid_soc = (soc_temp_dc > -2000 && soc_temp_dc < 1500);
	int32_t t = valid_dom ? dom_temp_dc : (valid_soc ? soc_temp_dc : -2730);
	bool any_crit = (therm_split && valid_soc && soc_temp_dc > any_too_hot_dc);

	if ((valid_dom && t >= DADA_THERM_CRIT_HALVE_DC_W52) ||
	    (therm_split && valid_soc && soc_temp_dc >= DADA_THERM_CRIT_HALVE_DC_W52)) {
		uint32_t half = top_sustained / 2u;
		return (cur_cap < half) ? cur_cap : half;
	}
	if ((valid_dom && t > th) || any_crit) {
		if (!nx789j) {
			uint32_t half = top_sustained / 2u;
			return (cur_cap < half) ? cur_cap : half;
		}
		return (cur_cap > 2u) ? (cur_cap - 2u) : 0u;
	}
	if (valid_dom && t > h) {
		return (cur_cap > 0u) ? (cur_cap - 1u) : 0u;
	}
	if (valid_dom && t < k && cur_cap < top_sustained) {
		uint32_t step = (nx789j && t <= (k - 80)) ? 2u : 1u;
		uint32_t next = cur_cap + step;
		return (next > top_sustained) ? top_sustained : next;
	}
	return cur_cap;
}

static inline uint32_t
dada_gpu_thermal_step_cap_w52(bool therm_split, int32_t gpu_temp_dc, int32_t soc_temp_dc,
    int32_t hot_dc, int32_t cool_dc, int32_t too_hot_dc, int32_t any_too_hot_dc,
    uint32_t cur_cap, uint32_t gpu_low, uint32_t gpu_high)
{
	bool valid_g = (gpu_temp_dc > -2000 && gpu_temp_dc < 1500);
	bool valid_s = (soc_temp_dc > -2000 && soc_temp_dc < 1500);

	if ((valid_g && gpu_temp_dc > too_hot_dc) || (therm_split && valid_s && soc_temp_dc > any_too_hot_dc)) {
		return gpu_low;
	}
	if (valid_g && gpu_temp_dc > hot_dc && cur_cap > gpu_low) {
		return cur_cap - 1u;
	}
	if (valid_g && gpu_temp_dc < cool_dc && cur_cap < gpu_high) {
		return cur_cap + 1u;
	}
	return cur_cap;
}

/*
 * Wave-68 SM8750-calibrated smooth GPU thermal ceiling controller (host-testable, FP_ARITH=0):
 *   - Aligns NX789J Adreno 830 (3nm SM8750 + vapor chamber/fan) GPU thermal thresholds with
 *     dada_cpu_thermal_step_cap_w52 and above hakios_dada_gpu.c floor_hot_dc (81.0 C), eliminating
 *     the 75 C gpu_cap=342 MHz vs 81 C active_floor=1100 MHz bang-bang sawtooth during sustained
 *     compute/3D workloads while preserving battery thermal L1/L2/L3 and >=105 C critical safety.
 *   - Smooth proportional step-down (-1 OPP over hot, -2 OPPs over too_hot, drop to gpu_low only
 *     at >=105 C or cross-domain emergency any_too_hot_dc) and fast +2 recovery when cooled.
 */
#define DADA_GPU_THERM_CRIT_DC_V68      1050    /* 105.0 C true Adreno 830 critical drop to gpu_low */

static inline uint32_t
dada_gpu_thermal_step_cap_v68(bool nx789j, bool therm_split, int profile, int fan_duty,
    int32_t gpu_temp_dc, int32_t soc_temp_dc,
    int32_t base_hot_dc, int32_t base_cool_dc, int32_t base_too_hot_dc, int32_t any_too_hot_dc,
    uint32_t cur_cap, uint32_t gpu_low, uint32_t gpu_high)
{
	if (!nx789j || !therm_split) {
		return dada_gpu_thermal_step_cap_w52(therm_split, gpu_temp_dc, soc_temp_dc,
		    base_hot_dc, base_cool_dc, base_too_hot_dc, any_too_hot_dc,
		    cur_cap, gpu_low, gpu_high);
	}
	int32_t h = base_hot_dc;
	int32_t k = base_cool_dc;
	int32_t th = base_too_hot_dc;

	if (profile == 2) {
		if (fan_duty >= 40) {
			h = MAX(h, 900);
			k = MAX(k, 820);
			th = MAX(th, 970);
		} else {
			h = MAX(h, 880);
			k = MAX(k, 800);
			th = MAX(th, 950);
		}
	} else if (profile == 1) {
		if (fan_duty >= 40) {
			h = MAX(h, 880);
			k = MAX(k, 800);
			th = MAX(th, 950);
		} else {
			h = MAX(h, 850);
			k = MAX(k, 780);
			th = MAX(th, 920);
		}
	} else {
		h = MAX(h, 820);
		k = MAX(k, 750);
		th = MAX(th, 900);
	}

	bool valid_g = (gpu_temp_dc > -2000 && gpu_temp_dc < 1500);
	bool valid_s = (soc_temp_dc > -2000 && soc_temp_dc < 1500);

	if ((valid_g && gpu_temp_dc >= DADA_GPU_THERM_CRIT_DC_V68) ||
	    (valid_s && soc_temp_dc > any_too_hot_dc)) {
		return gpu_low;
	}
	if (valid_g && gpu_temp_dc > th) {
		return (cur_cap > gpu_low + 2u) ? (cur_cap - 2u) : gpu_low;
	}
	if (valid_g && gpu_temp_dc > h) {
		return (cur_cap > gpu_low) ? (cur_cap - 1u) : gpu_low;
	}
	if (valid_g && gpu_temp_dc < k && cur_cap < gpu_high) {
		uint32_t step = (gpu_temp_dc <= (k - 60)) ? 2u : 1u;
		uint32_t next = cur_cap + step;
		return (next > gpu_high) ? gpu_high : next;
	}
	return cur_cap;
}

/*
 * Wave-52 SM8750-calibrated iOS OSThermalPressureLevel (wraps dada_ios_thermal_pressure_w25):
 *   - Prevents normal 85-102 C single-core Oryon die junction spikes (on a cool 38 C battery with
 *     20,000 RPM fan) from broadcasting TRAPPING (3) / SLEEPING (4) thermal emergencies to iOS
 *     frameworks (WebKit, CoreText, SQLite, GCD).
 *   - Preserves battery thermal safety (batt_lvl 1/2/3) and non-NX789J behavior identically.
 */

static uint32_t cpu(bool rm,int t,int peak,uint32_t cap,uint32_t top){
 struct dada_cpu_profile_cfg cfg;
 dada_cpu_profile_params(2,rm?2400000:0,0,0,rm?750:950,rm?700:900,rm?850:1050,true,&cfg);
 assert(cfg.perf_max_khz==3532800 && cfg.prime_max_khz==4089600);
 return dada_cpu_thermal_step_cap_w52(rm,true,2,0,1,t,peak,cfg.cpu_hot_dc,cfg.cpu_cool_dc,cfg.cpu_too_hot_dc,dada_any_too_hot_dc_w52(rm,false,950,2,0),cap,top);
}
static uint32_t gpu(bool rm,int t,int peak,uint32_t cap){
 return dada_gpu_thermal_step_cap_v68(rm,true,2,0,t,peak,rm?750:950,rm?700:900,rm?850:1050,dada_any_too_hot_dc_w52(rm,false,950,2,0),cap,3,14);
}
int main(void){
 matches_chip=true;
 assert(!dada_uses_rm_governor());
 device="dodge";assert(!dada_uses_rm_governor());
 device="dada";matches_chip=false;assert(!dada_uses_rm_governor());
 matches_chip=true;bool d=dada_uses_rm_governor();assert(d);
 device="nx789j";bool r=dada_uses_rm_governor();assert(r);
 uint32_t a,i,z;bool dyn;
 dada_cpu_ddr_gov_resolve(d,true,false,0,false,0,false,0,&a,&i,&z,&dyn);
 assert(dyn && a==0x2000 && i==0x600 && z==0x200);
 assert(dada_cpu_ddr_boot_ib(d,true,false,0)==0);
 assert(dada_cpu_stage_resolve(false,0,d)==3);
 assert(cpu(false,1011,1011,13,13)==6 && cpu(d,1011,1011,13,13)==12);
 assert(cpu(d,680,1011,15,15)==15);
 assert(cpu(d,990,990,13,13)==13 && cpu(d,991,991,13,13)==12);
 assert(cpu(d,1071,1071,13,13)==11 && cpu(d,1150,1150,13,13)==6);
 assert(gpu(false,680,1011,14)==3 && gpu(d,680,1011,14)==14);
 assert(gpu(d,880,880,14)==14 && gpu(d,881,881,14)==13 && gpu(d,951,951,14)==12);
 assert(gpu(d,1050,1050,14)==3 && gpu(d,720,1121,14)==3);
 assert(gpu(d,720,720,3)==5 && cpu(d,780,780,6,13)==8);
 unsigned n=0;
 for(int t=-200;t<=1250;t++)for(int p=t;p<=1250;p+=19)for(unsigned c=3;c<=14;c++){
  uint32_t x=cpu(d,t,p,c,15),y=gpu(d,t,p,c);
  assert(x==cpu(r,t,p,c,15)&&x<=15 && y==gpu(r,t,p,c) && y>=3 && y<=14);
  if(t>=1050 || p>1120)assert(y==3);
  if(p>=1150)assert(x<=7);
  n++;
 }
 printf("PASS %u combinations, zero fan. Simulated one update from full caps, domain 101.1C, GPU 68C: old prime 13->6 new 13->12, old GPU 14->3 new 14->14. No duration or score prediction.\n",n);
}