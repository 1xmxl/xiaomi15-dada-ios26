#pragma once
#ifdef __cplusplus
extern "C" {
#endif
extern unsigned dada_diag110;
extern uint64_t dada_main110, dada_size110;
void dada_pa110(unsigned path,uint64_t pa,uint64_t len,uint64_t high);
void dada_sample110(unsigned kind);
#ifdef __cplusplus
}
#endif
#define D110_PA(path,pa,len,high) do { if (__builtin_expect(dada_diag110 != 0,0)) \
    dada_pa110((path),(pa),(len),(high)); } while(0)
#define D110_SAMPLE(kind) do { if (__builtin_expect(dada_diag110 != 0,0)) dada_sample110(kind); } while(0)
