#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>
#include <string.h>
#include <stdarg.h>
#define MAX(a,b) ((a)>(b)?(a):(b))
#define MIN(a,b) ((a)<(b)?(a):(b))
static struct {uint32_t top_sustained;} dom[2]={{15},{13}};
static void absolutetime_to_nanoseconds(uint64_t v,uint64_t *n){*n=v;}
static unsigned lines, bytes, longest;
__attribute__((format(printf,1,2))) static void say(const char *fmt,...) {
 char buf[192];va_list va; va_start(va,fmt);int n=vsnprintf(buf,sizeof buf,fmt,va);va_end(va);
 assert(n>0 && n+6<192);if(n+6>longest)longest=n+6;lines++;bytes+=n+6;
 if(lines<=18)printf("dcpu: %s",buf);
}
#define D94_SCHED 1
#include "sched94.inc"
#define DADA_PRIME_SC_MAX_KHZ_W46       4089600u/* profile=1 cool 1T Prime boost cap (L13 hw_sustained) */
#define DADA_PRIME_SC_MAX_SOC_DC_W46    780     /* <78.0 C SoC for profile=1 1T 4.09 GHz boost */
#define DADA_PRIME_SC_MAX_BATT_DC_W46   395     /* <39.5 C battery for profile=1 1T 4.09 GHz boost */
#define DADA_PRIME_TURBO_MAX_KHZ_W47    4320000u/* SM8750 L15 official 4.32 GHz single-core Prime turbo */
#define DADA_PRIME_TURBO_SOC_DC_W47     740     /* <74.0 C SoC required for >hw_sustained 1T turbo */
#define DADA_PRIME_TURBO_BATT_DC_W47    385     /* <38.5 C battery required for >hw_sustained 1T turbo */
#define DADA_PRIME_TURBO_FAN_SOC_W51    800     /* <80.0 C SoC for 1T 4.32 GHz when RedMagic fan >= 40% */
#define DADA_PRIME_TURBO_FAN_BATT_W51   410     /* <41.0 C battery for 1T 4.32 GHz when RedMagic fan >= 40% */
#define DADA_PRIME_TURBO_L14_KHZ_W52    4204800u/* SM8750 Prime L14 intermediate turbo OPP */
#define DADA_PRIME_TURBO_L15_FAN_DC_W52 920     /* <92.0 C Prime junction for 4.32 GHz with active fan >= 40% */
#define DADA_PRIME_TURBO_L14_FAN_DC_W52 980     /* <98.0 C Prime junction for 4.20 GHz with active fan >= 40% */
#define DADA_PRIME_TURBO_L13_FAN_DC_W52 1010    /* <101.0 C Prime junction for profile=1 4.09 GHz with active fan >= 40% */
#define DADA_PRIME_TURBO_BATT_FAN_W52   415     /* <41.5 C battery for active-fan Prime turbo */
#define DADA_PRIME_TURBO_L15_PAS_DC_W52 820     /* <82.0 C Prime junction for passive 4.32 GHz */
#define DADA_PRIME_TURBO_L14_PAS_DC_W52 880     /* <88.0 C Prime junction for passive 4.20 GHz */
#define DADA_PRIME_TURBO_L13_PAS_DC_W52 920     /* <92.0 C Prime junction for passive profile=1 4.09 GHz */
#define DADA_PRIME_TURBO_BATT_PAS_W52   395     /* <39.5 C battery for passive Prime turbo */
#define DADA_THERM_CRIT_HALVE_DC_W52    1150    /* >=115.0 C true critical (10 C under SM8750 DT 125 C critical) halves cap */
static uint32_t dada_cpu_level_for_max_khz(const uint32_t *khz, uint32_t levels, uint32_t hw_sustained, uint32_t max_khz)
{
	uint32_t top;

	if (levels == 0u) {
		return 0u;
	}
	top = hw_sustained < levels ? hw_sustained : (levels - 1u);
	if (max_khz == 0u) {
		return top;
	}
	while (top > 0u && khz[top] > max_khz) {
		top--;
	}
	return top;
}
static uint32_t dada_cpu_prime_sc_boost_cap_w46(int profile, bool panel_dark, bool compute_burst,
    uint32_t cur_cap, uint32_t top_sustained, uint32_t hw_sustained, uint32_t levels,
    const uint32_t *khz, uint32_t prime_override_khz, uint32_t perf_busy_sum,
    uint32_t prime_busy_sum, int32_t soc_temp_dc, int32_t batt_dc, uint32_t batt_therm_lvl)
{
	if (profile != 1 || panel_dark || !compute_burst || prime_override_khz != 0u ||
	    batt_therm_lvl != 0u || khz == NULL || levels == 0u) {
		return cur_cap;
	}
	if (cur_cap < top_sustained || hw_sustained <= cur_cap) {
		return cur_cap;
	}
	if (prime_busy_sum > 1250u || perf_busy_sum > 1500u) {
		return cur_cap;
	}
	if (soc_temp_dc > -2000 && soc_temp_dc < 1500 && soc_temp_dc >= DADA_PRIME_SC_MAX_SOC_DC_W46) {
		return cur_cap;
	}
	if (batt_dc > -2000 && batt_dc < 1500 && batt_dc >= DADA_PRIME_SC_MAX_BATT_DC_W46) {
		return cur_cap;
	}
	uint32_t sc_lvl = dada_cpu_level_for_max_khz(khz, levels, hw_sustained, DADA_PRIME_SC_MAX_KHZ_W46);
	return (sc_lvl > cur_cap) ? sc_lvl : cur_cap;
}
static uint32_t dada_cpu_prime_sc_turbo_cap_w52(bool turbo_en, int profile, bool panel_dark, bool compute_burst,
    uint32_t cur_cap, uint32_t top_sustained, uint32_t hw_sustained, uint32_t levels,
    const uint32_t *khz, uint32_t prime_override_khz, uint32_t perf_busy_sum,
    uint32_t prime_busy_sum, int32_t prime_temp_dc, int32_t batt_dc, uint32_t batt_therm_lvl,
    int fan_duty)
{
	if (!turbo_en) {
		return dada_cpu_prime_sc_boost_cap_w46(profile, panel_dark, compute_burst,
		    cur_cap, top_sustained, hw_sustained, levels, khz, prime_override_khz,
		    perf_busy_sum, prime_busy_sum, prime_temp_dc, batt_dc, batt_therm_lvl);
	}
	if (panel_dark || prime_override_khz != 0u || batt_therm_lvl != 0u ||
	    khz == NULL || levels == 0u || (profile != 1 && profile != 2)) {
		return cur_cap;
	}
	if (profile == 1 && !compute_burst) {
		return cur_cap;
	}
	if (cur_cap < top_sustained) {
		return cur_cap;
	}
	if (prime_busy_sum > 1250u || perf_busy_sum > 1500u) {
		return cur_cap;
	}
	bool active_fan = (fan_duty >= 40);
	int32_t batt_lim = active_fan ? DADA_PRIME_TURBO_BATT_FAN_W52 : DADA_PRIME_TURBO_BATT_PAS_W52;
	if (batt_dc > -2000 && batt_dc < 1500 && batt_dc >= batt_lim) {
		return cur_cap;
	}
	int32_t l15_lim = active_fan ? DADA_PRIME_TURBO_L15_FAN_DC_W52 : DADA_PRIME_TURBO_L15_PAS_DC_W52;
	int32_t l14_lim = active_fan ? DADA_PRIME_TURBO_L14_FAN_DC_W52 : DADA_PRIME_TURBO_L14_PAS_DC_W52;
	int32_t l13_lim = active_fan ? DADA_PRIME_TURBO_L13_FAN_DC_W52 : DADA_PRIME_TURBO_L13_PAS_DC_W52;
	bool valid_t = (prime_temp_dc > -2000 && prime_temp_dc < 1500);
	uint32_t target_khz = 0u;

	if (!valid_t || prime_temp_dc < l15_lim) {
		target_khz = DADA_PRIME_TURBO_MAX_KHZ_W47; /* 4.32 GHz L15 */
	} else if (prime_temp_dc < l14_lim) {
		target_khz = DADA_PRIME_TURBO_L14_KHZ_W52; /* 4.20 GHz L14 */
	} else if (prime_temp_dc < l13_lim) {
		target_khz = DADA_PRIME_SC_MAX_KHZ_W46;    /* 4.09 GHz L13 hw_sustained */
	} else {
		return cur_cap;
	}

	uint32_t top = levels - 1u;
	if (target_khz <= DADA_PRIME_SC_MAX_KHZ_W46 && hw_sustained < top) {
		top = hw_sustained;
	}
	while (top > cur_cap && khz[top] > target_khz) {
		top--;
	}
	return (top > cur_cap) ? top : cur_cap;
}
static uint32_t dada_cpu_thermal_step_cap_w52(bool nx789j, bool therm_split, int profile, int fan_duty,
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
static bool hakios_should_migrate_perf_to_prime_w46(int cur_cpu, uint64_t idle_map, uint64_t prime_mask,
    int pri, int mode, bool panel_dark, bool compute_burst)
{
	if (panel_dark || mode == 0 || prime_mask == 0ULL || idle_map == 0ULL ||
	    cur_cpu < 0 || cur_cpu >= 64) {
		return false;
	}
	if (mode != 2 && !compute_burst) {
		return false;
	}
	if (pri < 31 || pri >= 80) {
		return false;
	}
	if (((prime_mask >> (unsigned)cur_cpu) & 1ULL) != 0ULL) {
		return false;   /* already on Prime: never bounce */
	}
	return (idle_map & prime_mask) != 0ULL;
}

#include "diag94.inc"
int hakios_prime_bias_get(void){return 1;}
void hakios_prime_sched_stats(uint64_t *p,uint64_t *q,uint64_t *r){*p=20;*q=10;*r=3;}
void hakios_prime_sched_stats_w46(uint64_t *m,uint32_t *b){*m=5;}
int main(void){
 uint32_t khz[16]={[13]=4089600,[14]=4204800,[15]=4320000},count=0;
 for(int f=0;f<=40;f+=40)for(int t=600;t<=1150;t++)for(int b=350;b<=435;b++)
 for(int p=0;p<3;p++){
 uint32_t top=dada_cpu_prime_sc_turbo_cap_w52(true,2,0,0,13,13,13,16,khz,0,p==1?1501:1500,p==2?1251:1250,t,b,0,f);
 assert(top==((p||b>=(f?415:395))?13:t<(f?920:820)?15:t<(f?980:880)?14:13)); count++;
 }
 for(int t=600;t<1150;t++)for(int f=0;f<=40;f+=40)for(int d=0;d<2;d++){
 uint32_t top=d?13:15;
 uint32_t newcap=dada_cpu_thermal_step_cap_w52(1,1,2,f,d,t,t,950,870,1020,1120,top,top);
 assert(newcap==top-(t>(f?1100:1070)?2:t>(f?1030:990)?1:0));count++;
 }
 for(int p=0;p<100;p++)for(int c=0;c<7;c++)for(int m=0;m<128;m++){
 assert(hakios_should_migrate_perf_to_prime_w46(c,m,0x60,p,2,false,true)==(c<5&&(m&96)&&p>=31&&p<80));count++;}
 d94_reset();d94_scheduler(0,96,false);d94_charge(99,0,1);
 for(int i=0;i<100000;i++){
 uint32_t l[]={i?10:16,i<2?12:15},a[]={10,13},e[]={10,15},b[]={950,990},sum[]={4750,990};
 int32_t t[]={1038,810};d94_flags[0]=3;d94_charge(5,0,1);d94_charge(0,1,1);d94_charge(0,2,2000);d94_charge(0,3,1000);
 d94_sample(20,i/50,l,a,e,b,sum,t,390,i%2?0x2000:0x3fff,4,0,127,1,96,0,1038,0,1,2);
 if(i==498){assert(d94_bins[0].pin==9960&&d94_bins[0].ms[16]==20&&d94_bins[1].delay==40&&d94_bins[1].reached==1);}
 if(i%500==499)assert(!d94_span&&!d94_bins[1].high);
 }
 assert(lines==1800);
 fprintf(stderr,"PASS %u policy cases, 100000 diagnostic samples, %u lines, max %u bytes, %u bytes/s synthetic\n",count,lines,longest,bytes/2000);
}
