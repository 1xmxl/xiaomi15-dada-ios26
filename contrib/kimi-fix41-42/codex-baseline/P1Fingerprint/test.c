#include <assert.h>
#include <string.h>
#include "probe.h"
#include "hakios_dada_fp_hw.h"

struct mock { unsigned step, fault; };
static int send_mock(void *ctx, void *buf, uint32_t length)
{
    struct mock *m = ctx;
    struct dada_gf_cmd_header *h = buf;
    assert(h->target_id==1002 && h->cmd_id==m->step && !h->flag);
    if (!m->step++) {
        assert(length==40 && ((struct dada_gf_cmd_pre_detect *)buf)->localtime_sec==1234);
        if (m->fault==1) return -1;
        if (m->fault==2) h->result=-1;
    } else {
        assert(length==48 && m->step==2);
        if (m->fault==3) return -1;
        if (m->fault==4) h->cmd_id++;
        if (m->fault==5) h->target_id++;
        if (m->fault==6) h->result=1;
        if (m->fault!=7)
            memset(((struct dada_gf_cmd_detect_sensor *)buf)->sensor_info,
                   m->fault==8 ? 255 : 42,16);
    }
    return 0;
}
int main(void)
{
    uint8_t info[16];
    assert(dada_sensor_probe(NULL,NULL,1234,info)==DADA_PROBE_UNAVAILABLE);
    assert(dada_sensor_probe(send_mock,NULL,0,info)==DADA_PROBE_UNAVAILABLE);
    assert(dada_sensor_probe(send_mock,NULL,1234,NULL)==DADA_PROBE_UNAVAILABLE);
    for (unsigned i=0; i<=8; ++i) {
        struct mock m={0,i};
        memset(info,88,16);
        enum dada_probe_status expected = !i ? DADA_PROBE_INFO_RECEIVED :
            i==1 || i==3 ? DADA_PROBE_TRANSPORT :
            i>=7 ? DADA_PROBE_EMPTY : DADA_PROBE_RESPONSE;
        assert(dada_sensor_probe(send_mock,&m,1234,info)==expected);
        assert(m.step==(i==1 || i==2 ? 1u : 2u));
        for (unsigned j=0; j<16; ++j) assert(info[j]==(i ? 0 : 42));
    }
}
