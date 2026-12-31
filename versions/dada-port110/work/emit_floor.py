from pathlib import Path
from emit_tests import section,work
import shutil,sys

def function(s,name):
    a=s.index('\n'+name+'(')
    a=s.rfind('\n',0,a)+1
    return s[a:s.index('\n}',a)+2]+'\n'

def emit(src,reference=None):
    out=work/'floor-tests'
    out.mkdir(exist_ok=True)
    s=(src/'hakios_dada_gpu.c').read_text(encoding='utf8')
    c=(src/'hakios_dada_cpu.c').read_text(encoding='utf8')
    assert 'time_taken(times[2 * slot + 1] - times[2 * slot], timed, times_pid[slot], 0u, false, 0ull, times[2 * slot]);' in s
    assert 'active_floor = preempt_on ? gpu_current_active_floor() : 0u;' in s
    names=['dada_gpu_classify_submit_ticks','dada_gpu_r1_preempt_net_ticks','dada_gpu_r1_preempt_floor_tier',
        'dada_gpu_compute_burst_floor_tier','time_taken','dada_gpu_active_floor_index_hot','hakios_dada_gpu_scroll_floor']
    (out/'account.inc').write_text((src/'w58_110.h').read_text()+'\n'+'\n'.join(function(s,k) for k in names),encoding='utf8',newline='\n')
    assert 'gpu_relimit = hakios_dada_gpu_set_thermal_cap(eff_gpu_cap);' in c
    assert 'want != gpu || gpu_relimit' in c
    assert c.index('if (frame_pacing && gpu_sustained') < c.index('bool gpu_relimit =') < c.index('uint32_t eff_blvl_gpu =')
    pace=section(c,'#define DADA_GP_W73_SPARE_STEP_US','/* ---- End V103q Wave-73')
    pace+=function(c,'dada_touch_boost_stage_v28')
    for name in ('DADA_BOOT_THERM_WINDOW_S_W25','DADA_BOOT_PERF_BASE_KHZ_W25','DADA_BOOT_PRIME_BASE_KHZ_W25',
                 'DADA_THERM_W66_MAX_TIER','DADA_THERM_W66_CONFIRM','DADA_STEADY_SOFT_L2_DC_W46','DADA_STEADY_SOFT_L3_DC_W46'):
        pace+=next(line for line in c.splitlines() if line.startswith('#define '+name+' '))+'\n'
    for name in ('dada_batt_therm_caps','dada_therm_smooth_state_w66'):
        pace+=section(c,'struct '+name+' {','\n};')+'\n};\n'
    for name in ('dada_boot_hot','dada_batt_therm_tier_w66','dada_batt_therm_caps_w66','dada_therm_cap_slew_w66'):
        pace+=function(c,name)
    if reference:
        rm=reference.read_text(encoding='utf8')
        cmp=''.join(function(rm,k) for k in ('dada_boot_hot','dada_batt_therm_tier_w73','dada_batt_therm_caps_w73'))
        cmp=cmp.replace('dada_boot_hot(', 'rm_boot_hot(')
        # RedMagic calls the old profiles for gaming/legacy. Compare its passive branch only.
        cmp=cmp.replace('dada_batt_therm_tier_w66(st, enabled, profile,','dada_batt_therm_tier_w66(st, enabled, false, profile,')
        cmp=cmp.replace('dada_batt_therm_caps_w66(tier, profile,','dada_batt_therm_caps_w66(tier, false, profile,')
        (out/'rm_thermal.inc').write_text(cmp,encoding='utf8',newline='\n')
    (out/'pace.inc').write_text(pace,encoding='utf8',newline='\n')
    frame=section(c,'bool use_w73 = nx789j','bool use_w66_caps')
    frame+=section(c,'uint32_t gp_cap_cpu =','burst_floor_khz = dada_cpu_burst_floor_khz_w73(')
    frame+=section(c,'if (frame_pacing && gpu_sustained','uint32_t eff_blvl_gpu =')
    (out/'frame.inc').write_text(frame,encoding='utf8',newline='\n')
    funcs=['gpu_auto_cap_idx','hakios_dada_gpu_set_thermal_cap','dada_gpu_clamp_speed_index',
           'dada_gpu_smooth_target_speed','gpu_apply_effective_speed_ex']
    (out/'vote.inc').write_text('\n'.join(function(s,k) for k in funcs),encoding='utf8',newline='\n')
    gov=section(c,'/* Only the governor may raise a single-queue clock request. */','if (short_sample && (touch_woken || gpu_burst_woken))')
    (out/'gov.inc').write_text(gov,encoding='utf8',newline='\n')
    shutil.copyfile(work/'test_floor.c',out/'test_floor.c')
if __name__=='__main__':emit(Path(sys.argv[1]),Path(sys.argv[2]) if len(sys.argv)>2 else None)
