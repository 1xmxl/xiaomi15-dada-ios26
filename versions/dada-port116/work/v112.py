"""V112, applied only after the pinned V111 overlays."""
from pathlib import Path
import shutil
def apply(ov):
    work=Path(__file__).resolve().parent
    dev=ov/'bsd/dev'
    sc=dev/'v103_sensors_inc'
    for n in ('motion112.h','motion112.inc','poll112.h','peak112.h'):
        shutil.copyfile(work/n,dev/n)
    def patch(path,*pairs):
        t=path.read_text('utf8')
        for a,z in pairs:
            if t.count(a)!=1:raise ValueError((path,a,t.count(a)))
            t=t.replace(a,z)
        path.write_text(t,encoding='utf8',newline='\n')
    core=sc/'annibale_sensors_v103.c'
    patch(core,
        ('static uint32_t sensor_reports;', '''static int say(const char *format, ...) __printflike(1, 2);
#include "../motion112.inc"
extern void dada_ssc_packet112(unsigned kind);
static uint32_t sensor_reports;'''),
        ('sensor_reported_locked();\n\tif (channels & ENV_ALS)', '''if(dada_diag110) {
        if(channels&ENV_ALS)sums112.src[1]++;
        if(channels&ENV_PROX)sums112.src[2]++;
        if(channels&ENV_CCT)sums112.src[3]++;
    }
    sensor_reported_locked();
    if (channels & ENV_ALS)'''),
        ('back_received_at = mach_absolute_time();\n\t\tsensor_reported_locked();','back_received_at = mach_absolute_time();\n        if(dada_diag110)sums112.src[1]++;\n        sensor_reported_locked();'),
        ('sensors_ssc_tick();\n\t\tpoll_hardware_sensors();','sensors_ssc_tick();\n        motion_dump112();\n\t\tpoll_hardware_sensors();'))
    t=core.read_text('utf8')
    assert t.count('ssc_channels &= ~ENV_CCT;')==2
    core.write_text(t.replace('ssc_channels &= ~ENV_CCT;', 'ssc_channels &= ~ENV_CCT;\n                if(dada_diag110)sums112.src[3]++;'),encoding='utf8',newline='\n')
    patch(sc/'annibale_sensors_ssc_extra.inc',
        ('memcpy(ssc_mag_cal.bias_milli,', '''bool same112=same_cal112(ssc_mag_cal.has_bias,ssc_mag_cal.status,(unsigned)status,
        ssc_mag_cal.bias_milli,bias_m,ssc_mag_cal.has_comp,has_comp,ssc_mag_cal.comp_milli,comp_m,
        ssc_mag_cal.has_scale,has_scale,ssc_mag_cal.scale_milli,scale_m);
    memcpy(ssc_mag_cal.bias_milli,'''),
        ('quiet111_reset(&q111,q111.dark);','''if(!same112) {
        quiet111_reset(&q111,q111.dark);
        motion_reset112(QCAL,q111.dark);
    }
    if(dada_diag110){if(same112)sums112.same++;else sums112.changed++;}'''),
        ('sensor_reported_locked();','if(dada_diag110)sums112.src[4]++;\n    sensor_reported_locked();'))
    patch(sc/'annibale_sensors_ssc.inc',
        ('quiet111_reset(&q111,q111.dark);','quiet111_reset(&q111,q111.dark);\n    motion_reset112(QSRV,q111.dark);'),
        ('if (dark111!=q111.dark) quiet111_reset(&q111,dark111);','if (dark111!=q111.dark) {quiet111_reset(&q111,dark111); motion_reset112(QDARK,dark111);}'),
        ('if (!now111 || quiet111_report','''dada_ssc_packet112(2);
    if(dada_diag110 && now111) {
        unsigned a=stream==&ssc_accel?0u:stream==&ssc_gyro?1u:2u;
        for(unsigned j=0;j<2;j++) (void)report112(&history112[j],a,stream->sample.sensor_xyz_milli,status,now111/1000000ull,j==1);
    }
    if (!now111 || quiet111_report'''),
        ('status,now111/1000000ull)) sensor_reported_locked();','status,now111/1000000ull)) {if(dada_diag110)sums112.src[0]++; sensor_reported_locked();}'),
        ('struct pb_reader er = { r.buf + r.pos, (size_t)flen, 0 };','dada_ssc_packet112(1);\n            struct pb_reader er = { r.buf + r.pos, (size_t)flen, 0 };'),
        ('if (epayload != NULL) {','if (er.pos!=er.len || !epayload)dada_ssc_packet112(3);\n            if (epayload != NULL) {'),
        ('\n}\n\nstatic void\nssc_qrtr_rx','\n    if(r.pos!=r.len)dada_ssc_packet112(3);\n}\n\nstatic void\nssc_qrtr_rx'),
        ('ssc_ind_count++;','dada_ssc_packet112(0);\n        if(end!=length)dada_ssc_packet112(3);\n        ssc_ind_count++;'),
        ('if (t == 0x02u && l >= 2u) {','if(t!=2u || l<2u)dada_ssc_packet112(3);\n            if (t == 0x02u && l >= 2u) {'),
        ('if ((size_t)2u + pb_len <= l) {','if(!pb_len || (size_t)2u+pb_len!=l)dada_ssc_packet112(3);\n                if ((size_t)2u + pb_len <= l) {'),
        ('\n\t} else if (ssc_rx_diag_logs < 16u) {','\n        if(at!=end)dada_ssc_packet112(3);\n\t} else if (ssc_rx_diag_logs < 16u) {'))
    patch(dev/'hakios_dada_wifi.c',
        ('#include "net111.inc"','#include "net111.inc"\n#include "peak112.h"'),
        ('struct net111 peak111={0};','struct net111 peak111={0};\n    struct peak112 step112={0},driver112={0};'),
        ('if(step111.wall>peak111.wall)peak111=step111;', '''if(step111.wall>peak111.wall) {
                peak111=step111;
                step112=capture112(begin108,&step111,step111.sb,step111.cb);
            }'''),
        ('if (cost108 > longest108) longest108 = cost108;', '''if (cost108 > longest108) {
            longest108=cost108;
            if(diag110) driver112=capture112(begin108,&step111,nw_wifi_stats.stage,nw_wifi_stats.scans);
        }'''),
        ('peak111=(struct net111){0};',r'''say("D112 wifi step_peak_at_us=%llu stage=%u/%u scans=%u/%u end_us=%llu\n",
                    us111(step112.when),step112.sa,step112.sb,step112.ca,step112.cb,tick108/1000);
                say("D112 wifi driver_peak_at_us=%llu stage=%u/%u scans=%u/%u end_us=%llu\n",
                    us111(driver112.when),driver112.sa,driver112.sb,driver112.ca,driver112.cb,tick108/1000);
                step112=(struct peak112){0};driver112=(struct peak112){0};
                peak111=(struct net111){0};'''))
    patch(dev/'redwood_adsp.c',
        ('static volatile uint32_t apr_sync_waiters;', '''static volatile uint32_t apr_sync_waiters;
#include "poll112.h"
static unsigned experiment112;
/* Only the link thread dispatches qrtr_input and its synchronous SSC callback. */
static unsigned packet112_mark[4];
void dada_ssc_packet112(unsigned);
void dada_ssc_packet112(unsigned k) {
    if(k<4)packet112_mark[k]++;
}'''),
        ('if (!is_play_write) {\n\t\t\tadsp_link_wake(true);\n\t\t} else if (__atomic_load_n(&link_idle_loops_atomic, __ATOMIC_ACQUIRE) >= 50u ||\n\t\t    __atomic_load_n(&apr_sync_waiters, __ATOMIC_ACQUIRE) != 0u) {\n\t\t\tadsp_link_wake(false);',
        '''if (playkick112(is_play_write,__atomic_load_n(&experiment112,__ATOMIC_ACQUIRE),
                __atomic_load_n(&link_idle_loops_atomic,__ATOMIC_ACQUIRE),
                __atomic_load_n(&apr_sync_waiters,__ATOMIC_ACQUIRE))) {
            adsp_link_wake(!is_play_write);'''),
        ('uint64_t window111=diag109?mach_absolute_time():0;', '''uint64_t window111=diag109?mach_absolute_time():0;
    unsigned mode112=0;
    if(!PE_parse_boot_argn("adsp_ssc_poll_ms",&mode112,sizeof(mode112)))
        (void)PE_parse_boot_argn("ap2",&mode112,sizeof(mode112));
    if(!dada || mode112!=2)mode112=0;
    __atomic_store_n(&experiment112,mode112,__ATOMIC_RELEASE);
    bool track112=mode112||diag109;
    struct link112 l112={0};'''),
        ('uint32_t cur_kick;\n\n\t\tuint64_t start110', '''uint32_t cur_kick;
        bool veto112=dark||sync_w||only_play||gave_up||!hakios_dada_panel_is_off;
        bool motion112=false, any112=false;
        if(track112)wait_us=interval112(&l112,now_us(),wait_us,mode112,dark,sync_w,only_play,
            veto112 || __atomic_load_n(&link_kick_gen,__ATOMIC_ACQUIRE)!=loop_kick_gen,idle_loops);

        uint64_t start110'''),
        ('if (cur_kick != loop_kick_gen) {','if (cur_kick != loop_kick_gen) {\n            l112.kicks+=cur_kick-loop_kick_gen;veto112=true;'),
        ('uint32_t db_before = doorbell.glink + doorbell.smp2p;', 'uint32_t smp112=doorbell.smp2p;\n        uint32_t db_before = doorbell.glink + doorbell.smp2p;'),
        ('bool saw_other_pkt = false, saw_play_done_pkt = false;', '''bool db112=had_activity;
        if(smp112!=doorbell.smp2p)veto112=true;
        bool saw_other_pkt = false, saw_play_done_pkt = false;'''),
        ('last = words;\n\t\t\tdsp_listen','veto112=true;\n            last = words;\n\t\t\tdsp_listen'),
        ('if (!fastrpc_was_open && fastrpc_now_open', 'if(fastrpc_was_open!=fastrpc_now_open)veto112=true;\n            if (!fastrpc_was_open && fastrpc_now_open'),
        ('if (from == CHANNEL_QRTR) {\n\t\t\t\tsaw_other_pkt = true;\n\t\t\t\tqrtr_input(packet->data, packet->length);', '''any112=true;
            if(from!=CHANNEL_QRTR){
                veto112=true;
                if(from==CHANNEL_PMIC)l112.p[P_PMIC]++;
                else if(from==CHANNEL_FASTRPC)l112.p[P_RPC]++;
                else l112.p[P_APR]++;
            }
            if (from == CHANNEL_QRTR) {
                saw_other_pkt = true;
                if(track112)bzero(packet112_mark,sizeof(packet112_mark));
                qrtr_input(packet->data,packet->length);
                if(track112) {
                    unsigned kind=class112(packet112_mark[0],packet112_mark[1],packet112_mark[2],packet112_mark[3]!=0);
                    l112.p[kind]++;
                    if(kind==P_MOTION)motion112=true;else veto112=true;
                }'''),
        ('saw_play_done_pkt = true;','saw_play_done_pkt = true;\n                        l112.p[P_PLAY]++;'),
        ('if (__builtin_expect(diag109 != 0, 0)) {','''if(track112) {
            if(db112&&!any112){l112.db++;veto112=true;}
            qualify112(&l112,now_us(),motion112,veto112 ||
                __atomic_load_n(&link_kick_gen,__ATOMIC_ACQUIRE)!=loop_kick_gen);
        }
        if (__builtin_expect(diag109 != 0, 0)) {
            if(awake110-start110>l112.worst)l112.worst=awake110-start110;'''),
        ('window111=end111;',r'''window111=end111;
                uint64_t worst112;
                absolutetime_to_nanoseconds(l112.worst,&worst112);
                redwood_tl("D112 link ssc_motion=%u ssc_other=%u qrtr_other=%u apr=%u play_done=%u pmic=%u fastrpc=%u db_only=%u kick=%u\n",
                    l112.p[P_MOTION],l112.p[P_SSC],l112.p[P_OTHER],l112.p[P_APR],l112.p[P_PLAY],
                    l112.p[P_PMIC],l112.p[P_RPC],l112.db,l112.kicks);
                redwood_tl("D112 poll mode=%u eligible=%u wait2ms=%u revoke=%u max_wait_us=%llu\n",
                    mode112,l112.eligible,l112.two,l112.revoke,worst112/1000);
                bzero(l112.p,sizeof(l112.p));
                l112.db=l112.kicks=l112.two=l112.revoke=l112.eligible=0;l112.worst=0;'''))
