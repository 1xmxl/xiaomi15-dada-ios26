#pragma once
/* Caller owns the existing ring/slumber lock, or is still in single-threaded init.
 * The hardware adapters below are also the fault injection boundary. */
enum ll110_state { LL_UNKNOWN, LL_BORROWED, LL_IDLE, LL_SPLIT };
struct ll110 {
    unsigned count, owned;
    uint32_t saved[2];
    bool routed, failed, stopping;
};
static inline enum ll110_state ll110_decode(uint32_t any, uint32_t all)
{
    if ((all & ~any) || any == 0xffffffffu || (any & 16u)) return LL_UNKNOWN;
    if ((any & 3u) == 3u || (any & 3u) != (all & 3u)) return LL_SPLIT;
    return (enum ll110_state)(any & 3u);
}
static bool ll110_op(unsigned i, bool enable, uint64_t deadline)
{
    unsigned op = enable ? 2 : 4, goal = enable ? 1 : 2;
    ll_write(i,0,op | 1);
    ll_write(i,0,op);
    bool ok = false;
    for (unsigned n=0; n<128; n++) {
        uint32_t all = ll_status(i,true), any = ll_status(i,false);
        if ((all & 16) && (all & 3)==goal && (any & 3)==goal && !(all & ~any) && any != 0xffffffffu) {
            ok = true;
            break;
        }
        if (ll_now() >= deadline) break;
        ll_pause();
    }
    ll_write(i,8,1);
    return ok;
}
static bool ll110_check(uint32_t a, uint32_t b)
{
    uint32_t r0=ll_gread(0), r1=ll_gread(1);
    return r0==a && r1==b;
}
static void ll110_off(struct ll110 *s)
{
    if (s->failed || (!s->owned && !s->routed)) return;
    if (s->routed) {
        ll_gwrite(0,s->saved[0]);
        ll_gwrite(1,s->saved[1]);
        if (!ll110_check(s->saved[0],s->saved[1])) {
            s->failed=true; /* Never pull a slice still targeted by GBIF. */
            return;
        }
        s->routed=false;
    }
    uint64_t end = ll_now()+ll_budget();
    for (unsigned n=s->count; n; n--) {
        unsigned i=n-1, bit=1u<<i;
        if (!(s->owned & bit)) continue;
        uint32_t any=ll_status(i,false), all=ll_status(i,true);
        enum ll110_state state=ll110_decode(any,all);
        if (state==LL_IDLE || (state==LL_BORROWED && ll110_op(i,false,end)))
            s->owned &= ~bit;
        else s->failed=true;
    }
}
static void ll110_on(struct ll110 *s, bool granted)
{
    if (!s->count || s->failed || s->stopping || s->routed) return;
    if (!granted) { s->failed=true; return; }
    uint64_t end=ll_now()+ll_budget();
    s->saved[0]=ll_gread(0);
    s->saved[1]=ll_gread(1);
    if (s->saved[0]==0xffffffffu || s->saved[1]==0xffffffffu) goto fail;
    for (unsigned i=0; i<s->count; i++) {
        uint32_t any=ll_status(i,false), all=ll_status(i,true);
        enum ll110_state state=ll110_decode(any,all);
        if (state==LL_BORROWED) continue;
        if (state!=LL_IDLE || ll_now()>=end) goto fail;
        s->owned |= 1u<<i;
        if (!ll110_op(i,true,end)) goto fail;
    }
    if (ll_now()>=end) goto fail;
    s->routed=true;
    ll_gwrite(1,0x09249249u);
    ll_gwrite(0,0x02492500u);
    if (ll110_check(0x02492500u,0x09249249u)) return;
fail:
    ll110_off(s);
    s->failed=true;
}
