/* Offline harness only. iola1999/hackios-xnu-kernel f3f0e7b annibale_cpufreq.c */
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#define os_atomic_load(p,m) (*(p))
#define os_atomic_store(p,v,m) (*(p)=(v))
#define NSEC_PER_MSEC 1000000ull
#define TSENS_GROUPS 2
static uint64_t now;
#define mach_absolute_time() now
#define absolutetime_to_nanoseconds(t,ns) (*(ns)=(t)*NSEC_PER_MSEC)
static uint32_t regs[2][64];
static uintptr_t tsens_base[2];
static const struct {int first,last;} tsens_groups[]={{1,14},{1,6}};
struct tsens_masks {uint32_t raw, expired;};
static struct {uint32_t count,key[16];} perf_domain[2];
static uint32_t returned, reply_words;
static int status_code;
#define tell(...) ((void)0)
#define PERF_LEVEL_GET 8
static int scmi_call(int msg,uint32_t *d,int n,uint32_t *key,uint32_t *words){
 *words=reply_words;*key=returned;return status_code;
}
#define TSENS_STATUS(sensor)    (0xa0 + 4 * (sensor))   /* last reading: [11:0] signed tenths of a degree */
#define TSENS_VALID             (1u << 21)
#define TSENS_STALE_MS          200     /* a reading older than this no longer stands in for a missing one */
#define TSENS_SENSORS           15      /* sensors are numbered from 1 and the widest group ends at 14 */
#define NO_READING              (-10000)
static uint64_t tsens_seen[TSENS_GROUPS][TSENS_SENSORS];
static bool 
tsens_hottest(unsigned group, int32_t *tenths, int32_t *per, struct tsens_masks *masks)
{
	uint64_t ns, now_ms;
	bool any = false;

	absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
	now_ms = (ns / NSEC_PER_MSEC) & 0xffffffffffffULL;
	if (per != NULL) {
		for (uint32_t s = 0; s < TSENS_SENSORS; s++) {
			per[s] = NO_READING;
		}
	}
	if (masks != NULL) {
		*masks = (struct tsens_masks){ 0 };
	}
	if (tsens_base[group] == 0) {
		return false;
	}
	for (uint32_t s = tsens_groups[group].first; s <= tsens_groups[group].last; s++) {
		uint32_t status = *(volatile uint32_t *)(tsens_base[group] + TSENS_STATUS(s));
		uint64_t seen = os_atomic_load(&tsens_seen[group][s], relaxed);
		int32_t t = (int32_t)(status << 20) >> 20;

		if (status & TSENS_VALID) {
			if (masks != NULL) {
				masks->raw |= 1u << s;
			}
			os_atomic_store(&tsens_seen[group][s], now_ms << 16 | (uint16_t)(int16_t)t, relaxed);
		} else if (seen == 0 || now_ms - (seen >> 16) > TSENS_STALE_MS) {
			if (masks != NULL && seen != 0) {
				masks->expired |= 1u << s;
			}
			continue;           /* nothing of its own for a while: this sensor is out */
		} else {
			t = (int16_t)(uint16_t)seen;
		}
		if (per != NULL) {
			per[s] = t;
		}
		if (!any || t > *tenths) {
			*tenths = t;
			any = true;
		}
	}
	return any;
}
static bool 
perf_read_level(uint32_t d, uint32_t *index)
{
	const __typeof__(perf_domain[0]) *pd = &perf_domain[d];
	uint32_t key, words = 1;
	int32_t status = scmi_call(PERF_LEVEL_GET, &d, 1, &key, &words);

	if (status != 0) {
		tell("cpufreq: SCMI domain %u: level query failed (status %d)\n", d, status);
		return false;
	}
	if (words == 0) {
		tell("cpufreq: SCMI domain %u: level reply has no key\n", d);
		return false;
	}
	for (uint32_t i = 0; i < pd->count; i++) {
		if (pd->key[i] == key) {
			*index = i;
			return true;
		}
	}
	tell("cpufreq: SCMI domain %u: unknown firmware level key %u\n", d, key);
	return false;
}
__declspec(dllexport) int sample(unsigned d,unsigned ms,unsigned a,unsigned b,unsigned *raw,unsigned *expired){
 now=ms;tsens_base[d]=(uintptr_t)&regs[d][0];regs[d][41]=a;regs[d][42]=b;
 int t=NO_READING;struct tsens_masks masks;
 bool valid=tsens_hottest(d,&t,NULL,&masks);
 *raw=masks.raw;*expired=masks.expired;
 return valid?t:NO_READING;
}
__declspec(dllexport) int readkey(unsigned key,unsigned words,int status){
 returned=key;reply_words=words;status_code=status;
 perf_domain[0].count=3; perf_domain[0].key[0]=2;perf_domain[0].key[1]=8;perf_domain[0].key[2]=17;
 unsigned index=100;
 if(!perf_read_level(0,&index))return -1;
 return (int)index;
}
