#include "diag110.h"
#include "dada_ranges.h"
extern bool redwood_input_panel_is_dark(void);
static uint32_t phys110[4][9], motion110[2][6];
void dada_pa110(unsigned path,uint64_t pa,uint64_t len,uint64_t high)
{
    unsigned bucket=5;
    if (pa >= dada_main110 && pa-dada_main110 < dada_size110 &&
        len <= dada_size110-(pa-dada_main110)) bucket=0;
    for (unsigned i=0; bucket==5 && i<DADA_NR; i++) {
        uint64_t off=pa-dada_whitelist[i].pa;
        if (off<dada_whitelist[i].len && len<=dada_whitelist[i].len-off) bucket=1+i;
    }
    if (!pa || !len) bucket=6;
    __atomic_add_fetch(&phys110[path][bucket],1,__ATOMIC_RELAXED);
    if (pa && ((pa & 4095) || pa>high || len-1>high-pa))
        __atomic_add_fetch(&phys110[path][7],1,__ATOMIC_RELAXED);
    if (path==1 || path==2) __atomic_add_fetch(&phys110[path][8],1,__ATOMIC_RELAXED);
}
void dada_sample110(unsigned kind)
{
    __atomic_add_fetch(&motion110[redwood_input_panel_is_dark()?1:0][kind],1,__ATOMIC_RELAXED);
}
static void report110(void)
{
    for (unsigned i=0; i<4; i++) {
        uint32_t v[9];
        for (unsigned j=0;j<9;j++) v[j]=__atomic_load_n(&phys110[i][j],__ATOMIC_RELAXED);
        say("D110 pa path=%u main=%u hi=%u,%u,%u low=%u other=%u fail=%u mask=%u contig=%u\n",
            i,v[0],v[1],v[2],v[3],v[4],v[5],v[6],v[7],v[8]);
    }
    for (unsigned i=0;i<2;i++) {
        uint32_t v[6];
        for (unsigned j=0;j<6;j++) v[j]=__atomic_load_n(&motion110[i][j],__ATOMIC_RELAXED);
        say("D110 IMU dark=%u accel=%u gyro=%u mag=%u WAIT=%u sleep=%u intr=%u\n",
            i,v[0],v[1],v[2],v[3],v[4],v[5]);
    }
}
