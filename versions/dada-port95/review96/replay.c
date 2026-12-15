typedef unsigned int uint32_t;
typedef int int32_t;
typedef _Bool bool;
#define MAX(x,y) ((x)>(y)?(x):(y))
#define DADA_THERM_CRIT_HALVE_DC_W52    1150    /* >=115.0 C true critical (10 C under SM8750 DT 125 C critical) halves cap */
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
__declspec(dllexport) int run(int d,int t,int soc,int cur) {
 return dada_cpu_thermal_step_cap_w52(1,1,2,0,d,t,soc,950,870,1020,dada_any_too_hot_dc_w52(1,0,950,2,0),cur,d==0?15:13);
}
