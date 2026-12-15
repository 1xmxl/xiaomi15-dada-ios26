#include <stdio.h>
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
#define DADA_THERM_CRIT_HALVE_DC_W52 1150
/* SM8750. Adapted from annibale_cpufreq.c (iola1999, f3f0e7b).
 * All state has one owner: cpu_thread, later governor_thread. */
struct d96_map { uint32_t key[64]; };
static struct d96_map keys96[4];

static bool d96_add(uint32_t *freq, struct d96_map *map, uint32_t pos,
    const uint32_t *e, uint32_t words, bool indexed)
{
	if (pos >= 64 || (words != 3 && words != 5) || (indexed && words != 5)) return false;
	uint32_t f = words == 5 && e[3] ? e[3] : e[0];
	uint32_t key = indexed ? e[4] : e[0];
	if (!f || f > 10000000u || key == ~0u) return false;
	for (uint32_t i = 0; i < pos; i++)
		if (freq[i] == f || map->key[i] == key) return false;
	while (pos && freq[pos-1] > f) {
		freq[pos] = freq[pos-1]; map->key[pos] = map->key[pos-1]; pos--;
	}
	freq[pos] = f; map->key[pos] = key;
	return true;
}

static int32_t d96_decode(const struct d96_map *map, uint32_t count,
    int transport, const uint32_t *out, uint32_t n)
{
	if (transport || n != 2 || out[0] || count > 64) return -1;
	for (uint32_t i = 0; i < count; i++) if (map->key[i] == out[1]) return (int32_t)i;
	return -1;
}

struct d96_sample { uint64_t stamp; int32_t t; bool valid; };
struct d96_heat {
	int32_t prev;
	uint32_t shadow, held, recovered, missing, reused, expired, last_mask;
	bool initialized, clean;
};
static struct d96_sample seen96[2][15];
static struct d96_heat heat96[2];
static bool d96_measure(struct d96_sample *s, uint64_t ms, uint32_t raw,
    int32_t *value, struct d96_heat *h)
{
	int32_t t = (int32_t)(raw << 20) >> 20;
	if ((raw & (1u << 21)) && t > -2000 && t < 1500) {
		s->stamp = ms; s->valid = true; s->t = t; *value = t;
		return true;
	}
	h->missing++;
	if (s->valid && ms >= s->stamp && ms - s->stamp <= 200u) {
		h->reused++; *value = s->t;
	} else {
		if (s->valid) h->expired++;
		s->valid = false; *value = INT32_MIN;
	}
	return false;
}

/* Track the original ceiling in parallel. Never defer the first cut, a rising
 * temperature, a sustained plateau, or severe cooling. One level of headroom
 * at most. Incomplete TSENS coverage cannot create a recovery opportunity. */
static uint32_t d96_adjust(struct d96_heat *h, uint32_t cur, uint32_t normal,
    uint32_t reference, uint32_t top, int32_t t, int32_t soc,
    bool clean, bool allow, bool perf)
{
	uint32_t next = normal;
	bool safe = allow && clean && h->clean && h->initialized && t >= 0 &&
	    soc >= t && soc <= 1040 && t <= 1020 && h->prev <= 1020;
	if (safe && perf && cur < top && h->prev > 990 && t > 990 &&
	    h->prev - t >= 5 && normal + 1u == cur && cur == h->shadow) {
		next = cur;
	}
	if (safe && t < 900 && soc < 990 && t <= h->prev &&
	    normal > cur && normal < top && (normal == cur + 1u ||
	    (t <= 820 && soc < 900 && h->prev - t >= 50))) next++;
	/* A large thermal excursion, battery event or invalid observation clears the credit. */
	next = MIN(next, reference + (safe ? 1u : 0u));
	if (!clean && next > cur) next = cur;
	if (next > normal && normal < cur) h->held++;
	if (next > normal && normal > cur) h->recovered++;
	h->prev = t; h->clean = clean; h->initialized = true; h->shadow = reference;
	return next;
}

static uint32_t 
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
static uint32_t step(int d,int t,int soc,int cap){
 return dada_cpu_thermal_step_cap_w52(true,true,2,0,d,t,soc,950,870,1020,1120,cap,d?13:15);
}
static int update(int d,int t,int soc,int cur,int clean,int allow){
 struct d96_heat *h=heat96+d;
 uint32_t ref=step(d,t,soc,h->initialized?(int)h->shadow:cur);
 uint32_t base=step(d,t,soc,cur);
 int next=d96_adjust(h,cur,base,ref,d?13:15,t,soc,clean,allow,!d);
 assert(next>=0 && next<=(d?13:15) && next<=ref+1);
 if(!clean || !allow || soc>1040 || t>1020)assert(next<=ref);
 if(!clean)assert(next<=cur);
 if(t>=1150 || soc>=1150)assert(next<=(d?6:7));
 return next;
}
int main(void) {
 uint32_t freq[64], out[]={0,0},e[5]={0};struct d96_map *m=keys96;
 for(unsigned n=0;n<64;n++){
  e[3]=(64-n)*1000;e[4]=10+3*n;
  assert(d96_add(freq,m,n,e,5,true));
 }
 for(unsigned n=0;n<64;n++){
  assert(freq[n]==(n+1)*1000);
  out[1]=10+(63-n)*3;
  assert(d96_decode(m,64,0,out,2)==n);
 }
 assert(!d96_add(freq,m,64,e,5,true));
 assert(!d96_add(freq,m,1,e,5,true));
 assert(d96_decode(m,64,-1,out,2)==-1 && d96_decode(m,64,0,out,1)==-1);
 out[0]=1; assert(d96_decode(m,64,0,out,2)==-1);out[0]=0;out[1]=18;
 assert(d96_decode(m,64,0,out,2)==-1);
 e[0]=3072000;assert(d96_add(freq,m,0,e,3,false)&&m->key[0]==3072000);
 struct d96_sample *p=seen96[0]; int v;uint32_t valid=1U<<21;
 assert(!d96_measure(p,0,0,&v,heat96)&&v==INT32_MIN);
 assert(d96_measure(p,1,valid+1010,&v,heat96)&&v==1010);
 assert(!d96_measure(p,201,0,&v,heat96)&&v==1010);
 assert(!d96_measure(p,202,0,&v,heat96)&&v==INT32_MIN);
 assert(!d96_measure(p,203,valid+1500,&v,heat96)&&v==INT32_MIN);
 assert(d96_measure(p,204,valid+4090,&v,heat96)&&v==-6);
 assert(!d96_measure(p,203,0,&v,heat96)&&v==INT32_MIN);
 assert(update(0,1010,1010,15,1,1)==14);
 assert(update(0,1000,1000,14,1,1)==14);
 assert(update(0,1000,1000,14,1,1)==13);
 assert(update(0,1050,1050,13,1,1)==11);
 assert(update(1,950,960,6,1,1)==6);
 assert(update(1,800,800,6,1,1)==9);
 assert(update(1,800,800,9,1,1)==11);
 assert(update(1,800,800,11,0,1)==11);
 memset(heat96,0,sizeof(heat96));
 assert(update(1,950,960,6,1,1)==6);
 assert(update(1,800,920,6,1,1)==8);
 memset(heat96,0,sizeof(heat96));
 for(int i=0;i<1000000;i++){
  int d=i&1,t=rand()%950+300,s=t+rand()%80;
  static int cur[]={11,13};
  cur[d]=update(d,t,s,cur[d],i%13!=1,i%11!=0);
 }
 puts("PASS SCMI 64 level inverse, bad replies, TSENS 200ms, 1000000 steps");
 memset(heat96,0,sizeof(heat96));
 int a,b,n=0,cur[]={15,13},plus[]={0,0},delta[]={0,0};
 while(scanf("%d %d",&a,&b)==2){
  n++;
  for(int d=0;d<2;d++){
   cur[d]=update(d,d?b:a,MAX(a,b),cur[d],1,1);
   int diff=cur[d]-(int)heat96[d].shadow;
   plus[d]+=diff>0;delta[d]+=diff;
  }
 }
 assert(n==426);
 for(int d=0;d<2;d++)printf("replay d=%d n=%d higher=%d net=%d hold=%u recovery=%u\n",d,n,plus[d],delta[d],heat96[d].held,heat96[d].recovered);
}
