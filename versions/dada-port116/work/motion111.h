#pragma once
/* sensors_lck serializes all updates. Rates are evaluated in host monotonic ms.
 * Compare to an anchor, not just adjacent frames, so slow rotation wakes up. */
struct quiet111 {
    uint64_t at[3], since, notice;
    int32_t ref[3][3];
    unsigned quality[3], seen;
    bool dark;
};
static inline void quiet111_reset(struct quiet111 *q, bool dark)
{
    q->seen=0; q->dark=dark; q->since=q->notice=0;
}
static inline uint64_t abs111(int64_t x) {return (uint64_t)(x<0?-x:x);}
static inline bool quiet111_report(struct quiet111 *q, unsigned axis, const int32_t *v,
                                    uint64_t status, uint64_t ms)
{
    if (q->dark || axis>2 || !ms || !status || status>3) {
        quiet111_reset(q,q->dark); return true;
    }
    for (unsigned i=0;i<3;i++) if ((q->seen & (1u<<i)) &&
        (ms<q->at[i] || ms-q->at[i]>125)) { quiet111_reset(q,false); break; }
    unsigned bit=1u<<axis;
    uint64_t delta=0, total=0;
    if (q->seen & bit) {
        for (unsigned i=0;i<3;i++) {
            delta+=abs111((int64_t)v[i]-q->ref[axis][i]);
            total+=abs111(v[i]);
        }
        /* mm/s², mrad/s, milli-uT. A quality transition invalidates the anchor. */
        if (q->quality[axis]!=status || (axis==0 && delta>260) ||
            (axis==1 && (total>42 || delta>24)) || (axis==2 && delta>(status==1?12000u:7500u)))
            quiet111_reset(q,false);
    }
    if (!(q->seen & bit)) {
        for (unsigned i=0;i<3;i++) q->ref[axis][i]=v[i];
        q->quality[axis]=(unsigned)status;
        q->seen|=bit;
        if (q->seen==7) q->since=ms;
    }
    q->at[axis]=ms;
    if (q->seen==7 && ms-q->since>=2000 && ms-q->notice<180) return false;
    q->notice=ms;
    return true;
}
