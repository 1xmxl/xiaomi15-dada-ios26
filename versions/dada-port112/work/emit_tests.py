"""Extract the compiled kernel's decision code for the Linux host tests."""
from pathlib import Path
import shutil,sys
work=Path(__file__).resolve().parent

def section(s,start,stop):
    if s.count(start)!=1: raise ValueError((start,s.count(start)))
    i=s.index(start)
    return s[i:s.index(stop,i)]

def emit(src,dest,hold):
    dest.mkdir(parents=True,exist_ok=True)
    def save(name,body):
        (dest/(name+'_under_test.inc')).write_text(body+'\n',encoding='utf8',newline='\n')
    t=(src/'hakios_dada_touch.c').read_text(encoding='utf8')
    i=(src/'redwood_input.c').read_text(encoding='utf8')
    c=(src/'hakios_dada_cpu.c').read_text(encoding='utf8')
    save('input',section(i,'#define RW_GUARD_MAX_SLOTS','static bool\ntouch_lock_guard_enabled')+
        section(i,'extern uint64_t redwood_touch_last, redwood_touch_activity;','static bool rw_panel_dark_cached;')+
        section(i,'void\nredwood_touch_post(uint32_t','#include <sys/sysctl.h>')+
        section(t,'static uint32_t\nd97_touch_wait(', 'static void\ndada_touch_thread'))
    save('contact',section(t,'bool stationary = down[i]', 'if (seen.touches++')+
        section(t,'if (stationary) redwood_touch_post_stationary(', 'down_seen_ms[i] = now_ms;'))
    save('poll',section(t,'uint64_t age_ms = dada_last_contact_ms','sleep_us(wait_us);'))
    save('cpu','\n'.join(section(c,'static inline uint32_t\n'+fn+'(', '\n}')+'\n}' for fn in (
        'dada_cpu_effective_boost_khz','dada_cpu_touch_boost_khz_v28')))
    save('boost',section(c,'uint32_t s1_khz = dada_cpu_touch_boost_khz_v28(', 'while (s1_bwant <'))
    shutil.copyfile(hold,dest/'pandora_touch_hold.h')
    shutil.copyfile(work/'test_touch.c',dest/'test_touch.c')

if __name__=='__main__':
    from build_v103 import AUD
    emit(Path(sys.argv[1]),work/'host-tests',AUD/'pandora_touch_hold.h')

