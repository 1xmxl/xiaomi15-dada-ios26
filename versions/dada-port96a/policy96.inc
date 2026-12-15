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
