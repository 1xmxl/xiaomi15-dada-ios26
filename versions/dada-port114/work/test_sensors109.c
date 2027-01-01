#include <stdbool.h>
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
#include <pthread.h>
#include <stdatomic.h>
#define _IOR(t,n,T) (0x40000000u | (sizeof(T)<<16) | ((t)<<8) | (n))
#define _IOWR(t,n,T) (0xc0000000u | (sizeof(T)<<16) | ((t)<<8) | (n))
#define os_atomic_load(a,b) (*(a))
#define lck_mtx_lock pthread_mutex_lock
#define lck_mtx_unlock pthread_mutex_unlock
typedef int wait_result_t;
typedef void *event_t;
enum {THREAD_AWAKENED,THREAD_ABORTSAFE,LCK_SLEEP_DEFAULT};
static bool dark,ssc_srv_up;
static int unprivileged,interrupted;
static unsigned ssc_pending_stops,ssc_streaming,ssc_failed,ssc_pending_configs;
static uint32_t motion_service_enabled,gyro_diag_enabled,mag_diag_enabled,accel_diag_enabled,sensor_reports;
static bool annibale_panel_is_off(void){return dark;}
#define kauth_cred_get() NULL
#define suser(a,b) unprivileged
static pthread_mutex_t sensors_lck=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t reports=PTHREAD_COND_INITIALIZER,ready=PTHREAD_COND_INITIALIZER;
static bool waiting;
static void thread_wakeup(event_t e){assert(e==&sensor_reports);pthread_cond_broadcast(&reports);}
static int lck_mtx_sleep(pthread_mutex_t *m,int flags,event_t e,int mode){
    assert(e==&sensor_reports && flags==LCK_SLEEP_DEFAULT && mode==THREAD_ABORTSAFE);
    if(interrupted)return 1;
    waiting=true;pthread_cond_signal(&ready);
    assert(!pthread_cond_wait(&reports,m));return THREAD_AWAKENED;
}
#include "sensors.inc"
static void *reader(void *p){assert(get(ANNIBALE_SENSORS_WAIT,p)==0);return NULL;}
int main(void){
    _Static_assert(sizeof(annibale_motion_snapshot_v1)==32 && sizeof(struct annibale_motion_snapshot_v2)==48,"layout");
    _Static_assert(ANNIBALE_SENSORS_GET_ACCEL_V2==0x40305304u && ANNIBALE_SENSORS_GET_GYRO_V2==0x40305305u &&
        ANNIBALE_SENSORS_GET_MAG_V2==0x40305308u && ANNIBALE_SENSORS_WAIT==0xc004530cu,"ABI");
    unsigned v2[]={ANNIBALE_SENSORS_GET_ACCEL_V2,ANNIBALE_SENSORS_GET_GYRO_V2,ANNIBALE_SENSORS_GET_MAG_V2};
    unsigned v1[]={ANNIBALE_SENSORS_GET_ACCEL_V1,ANNIBALE_SENSORS_GET_GYRO_V1,ANNIBALE_SENSORS_GET_MAG_V1};
    unsigned *diag[]={&accel_diag_enabled,&gyro_diag_enabled,&mag_diag_enabled};
    struct ssc_motion_stream *s[]={&ssc_accel,&ssc_gyro,&ssc_mag};
    for (int i=0;i<3;i++){
        struct annibale_motion_snapshot_v2 out={0};
        motion_service_enabled=0;
        assert(get(v2[i],&out)==ENOTTY);
        motion_service_enabled=1;unprivileged=1;
        assert(get(v2[i],&out)==EPERM);unprivileged=0;
        assert(get(v1[i],&out)==ENOTTY);
        ssc_srv_up=false;assert(get(v2[i],&out)==EAGAIN);
        ssc_srv_up=true;assert(get(v2[i],&out)==EAGAIN);
        s[i]->suid.valid=true;assert(get(v2[i],&out)==EAGAIN);
        s[i]->sample.received_at=3;s[i]->sample.sequence=UINT32_MAX;
        s[i]->sample.sensor_xyz_milli[1]=-510;
        assert(!get(v2[i],&out)&&out.sample.sequence==UINT32_MAX&&!out.flags);
        s[i]->sample.sequence++;s[i]->ssc_ticks=77;s[i]->has_ssc_ticks=true;
        assert(!get(v2[i],&out)&&out.sample.sequence==0&&out.ssc_ticks==77&&out.flags==1&&out.sample.sensor_xyz_milli[1]==-510);
        *diag[i]=1;assert(!get(v1[i],&out));unprivileged=1;assert(get(v1[i],&out)==EPERM);unprivileged=0;
        *diag[i]=0;
    }
    unsigned mask=(1u<<SSC_ACCEL)|(1u<<SSC_GYRO)|(1u<<SSC_MAG);
    ssc_streaming=mask|(1u<<SSC_PEDOMETER)|(1u<<SSC_PROX);
    dark=true;ssc_pending_configs=mask;ssc_follow_demand();assert(ssc_pending_stops==mask && !(ssc_pending_configs&mask));
    dark=false;ssc_streaming=0;ssc_follow_demand();assert((ssc_pending_configs&mask)==mask);
    uint32_t last=UINT32_MAX;sensor_reports=UINT32_MAX;
    pthread_t r;assert(!pthread_create(&r,NULL,reader,&last));
    pthread_mutex_lock(&sensors_lck);
    while(!waiting)pthread_cond_wait(&ready,&sensors_lck);
    sensor_reported_locked();pthread_mutex_unlock(&sensors_lck);
    assert(!pthread_join(r,NULL));assert(last==0);
    interrupted=1;assert(get(ANNIBALE_SENSORS_WAIT,&last)==EINTR);
    last=9;assert(!get(ANNIBALE_SENSORS_WAIT,&last)&&last==0);
    puts("PASS sensors 3 V2 ABIs + V1 diagnostics, EPERM/EAGAIN/ENOTTY, wrap, WAIT/wakeup/EINTR, dark/wake/prox/pedometer");
}
