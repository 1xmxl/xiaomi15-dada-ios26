"""V111 local overlay. Fail on drift of every anchor."""
from pathlib import Path
import shutil
work=Path(__file__).resolve().parent
def apply(ov,base):
    dev=ov/'bsd/dev'
    io=ov/'iokit/Kernel'
    inc=dev/'v103_sensors_inc'
    def patch(path,*items):
        s=path.read_text('utf8')
        for a,b in zip(items[::2],items[1::2]):
            if s.count(a)!=1: raise RuntimeError((path,a,s.count(a)))
            s=s.replace(a,b)
        path.write_text(s,encoding='utf8',newline='\n')
    for name in ('motion111.h','top111.h','top111.inc','cpu111.h','caps111.h','net111.h','net111.inc'):
        shutil.copyfile(work/name,dev/name)
    for name in ('surface111.h','surface111.inc'):shutil.copyfile(work/name,io/name)
    patch(inc/'annibale_sensors_v103.c','static uint32_t motion_service_enabled;', '''#include "../motion111.h"
static struct quiet111 q111;
static uint32_t mode111 = 1;
static uint32_t motion_service_enabled;''',
        'PE_parse_boot_argn("dada_imu_orient", &motion_service_enabled, sizeof(motion_service_enabled));',
        '''PE_parse_boot_argn("dada_imu_orient", &motion_service_enabled, sizeof(motion_service_enabled));
    if (!PE_parse_boot_argn("sensors_v2_mode",&mode111,sizeof(mode111)))
        (void)PE_parse_boot_argn("sv",&mode111,sizeof(mode111));
    if (mode111>2) mode111=2;
    if (!mode111) motion_service_enabled=0;
    say("D111 V2 mode=%u enabled=%u\\n",mode111,motion_service_enabled);''')
    patch(inc/'annibale_sensors_ssc.inc',
        'sensor_reported_locked();','''uint64_t now111=0;
    if (mode111==1 && motion_service_enabled) absolutetime_to_nanoseconds(stream->sample.received_at,&now111);
    if (!now111 || quiet111_report(&q111,stream==&ssc_accel?0:stream==&ssc_gyro?1:2,
        stream->sample.sensor_xyz_milli,status,now111/1000000ull)) sensor_reported_locked();''',
        'ssc_service_generation++;','ssc_service_generation++;\n\tquiet111_reset(&q111,q111.dark);',
        'ssc_pending_stops = ssc_streaming & rest;','''bool dark111=(rest & (1u<<SSC_ACCEL))!=0;
    if (dark111!=q111.dark) quiet111_reset(&q111,dark111);
    ssc_pending_stops = ssc_streaming & rest;''')
    patch(inc/'annibale_sensors_ssc_extra.inc','ssc_mag_cal.status = (uint32_t)status;',
        '''quiet111_reset(&q111,q111.dark);
    ssc_mag_cal.status = (uint32_t)status;''')
    kern=ov/'osfmk/kern'
    for f in ('top111.h','task111.inc'):shutil.copyfile(work/f,kern/f)
    task=kern/'task.c'
    task.write_text(task.read_text('utf8')+'\n#include "task111.inc"\n',encoding='utf8',newline='\n')
    top=dev/'hakios_cputop.c' 
    shutil.copyfile(base/'bsd/dev/hakios_cputop.c',top)
    patch(top,'static uint32_t cputop_seconds;', 'static uint32_t cputop_seconds;\n#include "top111.inc"',
        'strlcpy(e->name, proc_best_name(p), sizeof(e->name));','''strlcpy(e->name, proc_best_name(p), sizeof(e->name));
    if (cputop_seconds && pid>0) top111_task(task,pid,e->name,e->took,i<cputop_was_count);''',
        'proc_iterate(PROC_ALLPROCLIST, cputop_one, NULL, NULL, NULL);',
        '''proc_iterate(PROC_ALLPROCLIST, cputop_one, NULL, NULL, NULL);
        top111_rotate();''')
    patch(dev/'hakios_dada_gpu.c','static TUNABLE(uint32_t, gpu_llcc_mode, "dadagpu_llcc", 0);',
        '''static TUNABLE(uint32_t, gpu_llcc_long, "dadagpu_llcc", 0xffffffffu);
static TUNABLE(uint32_t, gpu_llcc_short, "gl", 0);
#define gpu_llcc_mode (gpu_llcc_long==0xffffffffu ? gpu_llcc_short : gpu_llcc_long)''')
    patch(dev/'redwood_adsp.c',
        'uint64_t slept110[2]={0}, work110[2]={0};',
        '''extern void redwood_tl(const char *,...) __printflike(1,2);
    uint64_t window111=diag109?mach_absolute_time():0;
    uint64_t slept110[2]={0}, work110[2]={0};''',
        'if (++cycles109 == 8192u) {','''if (++cycles109 == 8192u) {
                uint64_t end111=mach_absolute_time(), elapsed111;
                absolutetime_to_nanoseconds(end111-window111,&elapsed111);
                window111=end111;
                redwood_tl("D111 ADSP window_us=%llu end_ticks=%llu\\n",elapsed111/1000,end111);''',
        'printf("D110 GLINK','redwood_tl("D110 GLINK','printf("D109 adsp cycles','redwood_tl("D109 adsp cycles')
    cpu_patch(dev,patch)
    io_patch(dev,io,patch)

def cpu_patch(dev,patch):
    patch(dev/'hakios_dada_cpu.c',
      '#define DADA_PRIME_TURBO_BATT_PAS_W52   395     /* <39.5 C battery for passive Prime turbo */','#define DADA_PRIME_TURBO_BATT_PAS_W52   395     /* <39.5 C battery for passive Prime turbo */\n#include "caps111.h"',
      'static bool d96_covered[2];','''#include "cpu111.h"
static struct cpu111 d111;
static uint32_t reread111(uintptr_t addr){ delay_for_interval(1,NSEC_PER_USEC);return rd(addr); }
static bool d96_covered[2];''',
      'uint32_t mask = 0, seen = 0;', 'uint32_t mask = 0, seen = 0;\n\tunsigned retry111=4;',
      'uint32_t v = rd(tsens_va[c] + 0xa0 + 4*s);',
      '''uint32_t v = rd(tsens_va[c] + 0xa0 + 4*s);
        if (c<2 && s && !(v & (1u<<21)))
            v=valid111(v,&retry111,dada_diag110?&d111:NULL,reread111,tsens_va[c]+0xa0+4*s);''',
      'struct dada_therm_smooth_state_w66 cpu_st = {0};',
      'struct dada_therm_smooth_state_w66 cpu_st = {0}, shadow_st111 = {0};',
      'uint32_t next_tier = dada_batt_therm_tier_w66(&therm_w66_st,',
      '''if(diag110){
                            d111.shadow_dc=shadow111(ds,dsrc,age108,cur_batt_dc,cpu_dc);
                            d111.shadow_tier=dada_batt_therm_tier_w66(&shadow_st111,g_batt_therm_en!=0,
                                __atomic_load_n(&g_game_pace_w73,__ATOMIC_ACQUIRE)!=0,g_cpu_profile,fan_duty_now,
                                d111.shadow_dc,therm_uptime_s,d111.shadow_tier);
                            d111.shadow_diff+=cpu_tier!=d111.shadow_tier;
                        }
                        uint32_t next_tier = dada_batt_therm_tier_w66(&therm_w66_st,''',
      'if (diag110 && !short_sample && d == 1u && (!d96_covered',
      '''if(diag110 && !short_sample && d==1u)
                reasons111(&d111,g_prime_turbo_en!=0,g_cpu_profile,panel_dark,compute_burst,
                    eff_cap[d],dom[d].top_sustained,g_prime_max_khz_override,busy_sum[0],busy_sum[1],
                    dom_temp[1],cpu_dc,g_batt_therm_en?cpu_blvl:0,fan_duty_now>=40,d96_covered[1]);
            if (diag110 && !short_sample && d == 1u && (!d96_covered''',
      'damp110++; delta110+=want-damped;', 'damp110++; delta110+=want-damped; ramp111(&d111,want,damped,level[d],knee_lvl,temp);',
      'say("D110 prime gap=',r'''extern void dada_surface111_dump(void);
                        dada_surface111_dump();
                        say("D111 D96 invalid=%u retry1=%u retry2=%u failed=%u limited=%u gap_eligible=%u\n",
                            d111.invalid,d111.first,d111.second,d111.failed,d111.limited,d111.gap_raise);
                        say("D111 W52 n=%u off/dark/override/tier/profile/burst=%u/%u/%u/%u/%u/%u\n",
                            d111.checks,d111.flags[0],d111.flags[1],d111.flags[2],d111.flags[3],d111.flags[4],
                            d111.flags[5]);
                        say("D111 W52 cap/prime_busy/perf_busy/batt/die=%u/%u/%u/%u/%u\n",
                            d111.flags[6],d111.flags[7],d111.flags[8],d111.flags[9],d111.flags[10]);
                        say("D111 ramp hits/steps=%u/%u w24=%u/%u USB shadow_dc=%d tier=%u diff=%u\n",
                            d111.step,d111.steps,d111.soft,d111.softs,d111.shadow_dc,d111.shadow_tier,d111.shadow_diff);
                        say("D110 prime gap=''')

def io_patch(dev,io,patch):
    patch(dev/'hakios_dada_wifi.c',
        'static void plat_sleep(unsigned int n) { if (n) ms(n); else us(200); }',
        '''#include "net111.inc"
static void plat_sleep(unsigned int n) {
    uint64_t t=active111()?mach_absolute_time():0;
    if(n) ms(n); else us(200);
    if(t) net111_wait(&step111,false,mach_absolute_time()-t);
}''',
        '\t\tms(settle);','''        uint64_t t=active111()?mach_absolute_time():0;
        ms(settle);
        if(t) net111_wait(&step111,true,mach_absolute_time()-t);''',
        'uint64_t quiet_start=0,','struct net111 peak111={0};\n    uint64_t quiet_start=0,',
        'uint64_t begin108 = mach_absolute_time();','''uint64_t before111=0;
        if(diag110){
            step111=(struct net111){.sa=nw_wifi_stats.stage,.ca=nw_wifi_stats.scans};
            __atomic_store_n(&owner111,current_thread(),__ATOMIC_RELAXED);
            before111=ticks111();
        }
        uint64_t begin108 = mach_absolute_time();''',
        'uint64_t pumped = diag110 ? mach_absolute_time() : 0;','''uint64_t pumped = diag110 ? mach_absolute_time() : 0;
        if(diag110){
            uint64_t after111=ticks111();
            __atomic_store_n(&owner111,THREAD_NULL,__ATOMIC_RELAXED);
            net111_end(&step111,pumped-begin108,before111,after111,nw_wifi_stats.stage,nw_wifi_stats.scans);
            if(step111.wall>peak111.wall)peak111=step111;
        }''',
        'say("D110 wifi ticks',r'''say("D111 peak step_wall_us=%llu step_cpu_us=%llu scan=%u/%u stage=%u/%u\n",
                   us111(peak111.wall),us111(peak111.cpu),peak111.ca,peak111.cb,peak111.sa,peak111.sb);
                say("D111 peak settle_calls=%u settle_wall_us=%llu plat_sleep_calls=%u plat_sleep_wall_us=%llu\n",
                    peak111.ns,us111(peak111.settle),peak111.np,us111(peak111.plat));
                peak111=(struct net111){0};
                say("D110 wifi ticks''')
    surf=io/'MiniIOSurface.cpp'
    patch(surf,
      '#define SURFACE_KEEP_FROM ', '#include "surface111.inc"\n#define SURFACE_KEEP_FROM ',
      'all += now - began;', 'if (dada_diag110) record111(5,0,0,0,false,allocSize,now-began);\n        all += now - began;',
      'case kSurfaceMethodSetCoreVideoBridgedKeys:\n\t\tif (args->structureInputDescriptor != NULL) {\n\t\t\tinMap = args->structureInputDescriptor->map(kIOMapReadOnly);\n\t\t\tif (inMap == NULL) {\n\t\t\t\treturn kIOReturnNoMemory;',
      'case kSurfaceMethodSetCoreVideoBridgedKeys:\n\t\tif (args->structureInputDescriptor != NULL) {\n\t\t\tinMap = args->structureInputDescriptor->map(kIOMapReadOnly);\n\t\t\tif (inMap == NULL) {\n\t\t\t\tif (dada_diag110 && selector!=kSurfaceMethodSetCoreVideoBridgedKeys)\n                    record111(selector==kSurfaceMethodSetBulkAttachments?3:selector-9,kIOReturnNoMemory);\n                return kIOReturnNoMemory;',
      'header[1] = ref->surface->shared()->valuesSeed;', '''header[1] = ref->surface->shared()->valuesSeed;
        if(dada_diag110 && !key[0])record111(6,0,sid,header[1],true);''',
      'ret = methodSetCoreVideoBridgedKeys(in, inSize);\n\t\t}\n\t\tOSSafeReleaseNULL(inMap);',
      '''ret = methodSetCoreVideoBridgedKeys(in, inSize);
        }
        if (dada_diag110 && selector!=kSurfaceMethodSetCoreVideoBridgedKeys)
            record111(selector==kSurfaceMethodSetBulkAttachments?3:selector-9,ret);
        OSSafeReleaseNULL(inMap);''',
      'ref->surface->syncBulkValuesSize();\n\t}\n\tIOLockUnlock(gSurfaceLock);\n\treturn ref ? kIOReturnSuccess : kIOReturnNotFound;',
      '''ref->surface->syncBulkValuesSize();
    }
    IOLockUnlock(gSurfaceLock);
    if(dada_diag110)record111(4,ref?kIOReturnSuccess:kIOReturnNotFound);
    return ref ? kIOReturnSuccess : kIOReturnNotFound;''')
