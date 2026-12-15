#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#define MPSS_L1_DEFAULT_DELAY_S_VAL    45U
#define MPSS_L1_BB_DEFAULT_DELAY_S     50U
#define MPSS_BB_READY_STABLE_MS        500ULL
#define MPSS_BB_READY_IPA_WAIT_MS      4000ULL
#define MPSS_BB_READY_FALLBACK_MS      8000ULL

static uint32_t
mpss_l1_default_delay_s(uint32_t mode, bool bb_bridge_enabled)
{
	/* Use the same startup schedule for standalone M2 as for M1 + CommCenter. */
	return (mode == 6U || (bb_bridge_enabled && mode >= 5U)) ?
	    MPSS_L1_BB_DEFAULT_DELAY_S : MPSS_L1_DEFAULT_DELAY_S_VAL;
}


int main(void){
 for(unsigned i=0;i<=6;i++) for(int b=0;b<2;b++)
 assert(mpss_l1_default_delay_s(i,b)==((i==6||(i==5&&b))?50:45));
 return 0;
}
