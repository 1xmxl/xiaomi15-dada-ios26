#pragma once
struct cpu111 {
    unsigned invalid,first,second,failed,limited,checks,gap_raise;
    unsigned flags[11], step,soft,steps,softs,shadow_tier,shadow_diff;
    int32_t shadow_dc;
};
static inline uint32_t valid111(uint32_t raw,unsigned *budget,struct cpu111 *d,
    uint32_t (*reader)(uintptr_t),uintptr_t addr)
{
    if(raw&(1u<<21)) return raw;
    if(d) d->invalid++;
    for(unsigned j=0;j<2;j++){
        if(!*budget){if(d)d->limited++;break;}
        --*budget;
        raw=reader(addr);
        if(raw&(1u<<21)){
            if(d){if(j)d->second++;else d->first++;}
            return raw;
        }
    }
    if(d)d->failed++;
    return raw;
}
