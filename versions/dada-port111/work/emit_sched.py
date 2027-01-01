"""Extract the actual idle policy, including hint overrides and final filters."""
from pathlib import Path
import shutil, sys, re
from emit_tests import section,work

def emit(src,dest):
    dest.mkdir(parents=True,exist_ok=True)
    sched=(src/'sched_prim.c').read_text()
    assert 'TUNABLE(uint32_t, hakios_fast_pri, "fast_pri", 0);' in sched
    assert 'int pick_pri = (thread->base_pri > thread->sched_pri) ? thread->base_pri : thread->sched_pri;' in sched
    branch=section(sched,'\tif (hakios_fast_pri != 0 && thread->sched_pri < BASEPRI_RTQUEUES)', '\n\t/*\n\t * At this point, we may have a processor hint')
    (dest/'old_picker.inc').write_text(branch)
    paths=[(src,'picker.inc')]
    if (work/'redmagic/hakios_cpu_idle.c').exists():
        paths.append((work/'redmagic','reference.inc'))
    for path,target in paths:
        s=(path/'hakios_cpu_idle.c').read_text()
        pure=section(s,'static inline int\nhakios_lsb_first64','/* W66_BG_PRIME_ISOLATION_PURE_END */')
        helpers=section(s,'bool hakios_should_override_idle_hint(int hint_cpu, uint64_t idle_map, int pri);','/* v54: quiet-bright Prime anti-ping-pong counters')
        (dest/target).write_text(pure+helpers)
    shutil.copyfile(work/'test_sched.c',dest/'test_sched.c')

if __name__=='__main__':
    emit(Path(sys.argv[1]),work/'sched-tests')

