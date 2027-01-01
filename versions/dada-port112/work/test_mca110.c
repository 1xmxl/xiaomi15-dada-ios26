/* The bus and time are simulated. The receive branch, transaction matching,
 * failure path, limit programming, confirmation and pending-stop gate are XNU code. */
#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>
#include <string.h>
#include <assert.h>
#include "mca_defs.inc"
#define MIN(a,b) ((a)<(b)?(a):(b))
#define tell(...) ((void)0)
#define os_atomic_load(p,k) (*(p))
#define os_atomic_inc(p,k) (++*(p))
#define thread_wakeup(p) ((void)0)
#define CHANNEL_PMIC 0
#define NSEC_PER_MSEC 1000000
#define dada 1
static const char *hakios_soc_device(void){return "dada";}
static struct {int up,channel[1];} glink={.up=1};
static struct {
    uint32_t opcode,property,result,seq,value,length,answers,mca_raw_len;
    bool wanted; uint8_t mca_raw[256];
} battmgr={.wanted=true};
static uint64_t now;
static int lock, supply_ok=1;
#define lck_mtx_lock(p) do {assert(lock==0);lock++;}while(0)
#define lck_mtx_unlock(p) do {assert(lock==1);lock--;}while(0)
#define clock_interval_to_deadline(ms,unit,p) do {assert(ms==1000);*(p)=now+ms;}while(0)
#define mach_absolute_time() now
#define lck_mtx_sleep_deadline(a,b,c,d,e) (now=(e))
static int glink_send(void*,void*,void*,uint32_t);
static bool dada_same_supply(const struct dada_supply *s){return supply_ok && s;}
static bool dada_can_resume(const struct dada_supply *s,const struct dada_limits *l){return supply_ok && s && l;}
#include "mca.inc"
enum fail { NONE,TX,DROP,WRONG_OWNER,WRONG_TYPE,OP,PROP,OLD_SEQ,NACK,SHORT,REORDER,DEAD,UNWANTED };
static unsigned fault,nth,count,enable,limit,bad_read;
static int glink_send(void *a,void *b,void *buf,uint32_t len){
    assert(!lock && a==&glink && b==glink.channel && len==276);
    uint32_t q[6];memcpy(q,buf,sizeof(q));
    assert(q[0]==BATTMGR_OWNER && q[1]==BATTMGR_REQUEST);
    unsigned f=++count==nth?fault:0;
    if(f==TX)return -1;
    if(f==DEAD){glink.up=0;return 0;}
    if(f==UNWANTED){battmgr.wanted=0;return 0;}
    uint32_t prop=q[3];
    if (q[2]==MCA_WRITE && f!=NACK) {
        if(prop==MCA_CHG_ENABLE){assert(q[5]<=1);enable=q[5];}
        if(prop==MCA_USB_INPUT_LIMIT)limit=q[5];
    }
    if(f==DROP)return 0;
    uint32_t r[70]={q[0]+(f==WRONG_OWNER),q[1]+(f==WRONG_TYPE),q[2]+(f==OP),
        prop+(f==PROP),f==NACK,q[4]-(f==OLD_SEQ),prop==MCA_CHG_ENABLE?enable:limit};
    if (bad_read==count) r[6]=prop==MCA_CHG_ENABLE ? !enable : 9999;
    if (f==REORDER) {r[5]--;receive((const uint8_t*)r,28);r[5]++;}
    receive((const uint8_t*)r,f==SHORT ? 23 : q[2]==MCA_WRITE ? 24 : 280);
    return 0;
}
static void reset(unsigned f,unsigned step) {
    glink.up=battmgr.wanted=supply_ok=1;
    count=bad_read=enable=0;limit=500;fault=f;nth=step;now=0;
}
int main(void){
    struct dada_limits l={1000,800,4200,200};
    struct dada_supply s;
    for(unsigned i=1;i<=UNWANTED;i++){
        reset(i,1);uint32_t v=710;
        assert(mca_get(MCA_USB_INPUT_LIMIT,&v)==(i==REORDER));
        assert(v==(i==REORDER?500:710) && !lock);
        if(i==DROP || i==OLD_SEQ || i==OP || i==PROP)assert(now==1000);
    }
    reset(0,0);uint32_t v=0,n=0;uint8_t r[6]={0};
    assert(dada_mca_request_raw(MCA_READ,MCA_USB_INPUT_LIMIT,&v,r+1,4,&n) && n==256);
    assert(v==500 && !r[0] && !r[5]);uint8_t invalid=2;
    assert(!mca_read_value(MCA_CHG_ENABLE,&invalid,1,&v));
    assert(!mca_read_value(MCA_USB_INPUT_LIMIT,&invalid,1,&v));
    reset(0,0);s=(struct dada_supply){0}; assert(dada_apply_limits(&s,&l,2));
    assert(count==9 && enable && s.applied && s.applied_ma==1000);
    for(unsigned i=1;i<=9;i++)for(unsigned j=1;j<=SHORT;j++){
        reset(j,i);s=(struct dada_supply){0};
        assert(!dada_apply_limits(&s,&l,2) && !s.applied && !lock);
        if(i<=2){
            assert(s.pending_stop && !s.paused_by_us);
            s.failures=4;assert(retry_stop(&s));assert(!s.pending_stop && !enable && s.paused_by_us);
        } else assert(!enable && s.paused_by_us);
    }
    for(int j=8;j<=9;j++){reset(0,0);s=(struct dada_supply){0};bad_read=j;
        assert(!dada_apply_limits(&s,&l,2) && !enable && !s.applied);}
    reset(0,0);s=(struct dada_supply){0};supply_ok=0;
    assert(!dada_apply_limits(&s,&l,2) && !enable);
    reset(0,0);s=(struct dada_supply){.applied=true,.last=l};assert(dada_apply_limits(&s,&l,2)==false && !enable);
    reset(0,0);enable=1;bad_read=2;dada_stop_charge(&s);assert(s.pending_stop);
    for(int i=0;i<5;i++){reset(DROP,1);assert(retry_stop(&s) && s.pending_stop);}
    reset(0,0);assert(retry_stop(&s) && s.paused_by_us && !s.pending_stop);
    puts("PASS MCA actual ACK match/late seq/drop/reorder/deadline/link-down, 9x9 faults, readback, 5 failed stops then confirmed");
}
