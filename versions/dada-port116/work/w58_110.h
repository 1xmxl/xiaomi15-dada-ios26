#pragma once
/* The start counter belongs to the submission, not the retire batch. */
struct w58_history { uint64_t start[2], epoch[2]; };
static inline unsigned w58_filter(struct w58_history *h, unsigned ring,
    uint64_t start, uint64_t epoch, uint64_t eff, unsigned tier, bool protect)
{
    if (ring > 1) return tier;
    uint64_t prior=h->start[ring], previous=h->epoch[ring];
    h->start[ring]=start;
    h->epoch[ring]=epoch;
    if (!start || !prior || previous!=epoch || start<=prior || !eff || !tier ||
        protect || tier>=3 || eff >= (ring ? 201600ull : 115200ull)) return tier;
    uint64_t other=h->start[ring^1u];
    if (other && h->epoch[ring^1u]==epoch &&
        (start>other ? start-other : other-start)<422400) return tier;
    uint64_t dt=start-prior;
    if (dt < 422400 || dt > 9600000 || eff*10 >= dt*3) return tier;
    return 0;
}
