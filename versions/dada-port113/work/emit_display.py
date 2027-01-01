"""Copy actual Dada wait and ownership code to a synthetic controller on the host."""
from pathlib import Path
import shutil, sys
from emit_tests import section,work

def emit(src, dest):
    dest.mkdir(parents=True,exist_ok=True)
    fb=(src/'MiniIOMobileFramebuffer.cpp').read_text(encoding='utf8')
    assert fb.count('kernel_thread_start_priority(&IOMobileFramebuffer::')==3
    assert fb.count('gFBPriority85 ? 85 : -1, &thread)')==3
    assert 'hakios_dada_scanout_wait_latch(gFBPriority85 ? 18000 : 12000)' in fb
    d=(src/'hakios_dada_dpu.c').read_text(encoding='utf8')
    (dest/'poll.inc').write_text(section(d,'static bool\nflush_taken_legacy(', 'static inline int\ndada_dpu_zc_select_slot('))
    (dest/'retire.inc').write_text(section(d,'static bool\nawait_scanout_flush(', 'static void\nkick('))
    ref=work/'redmagic/hakios_dada_dpu.c'
    if ref.exists():
        orig=section(ref.read_text(encoding='utf8'),'static inline uint32_t\ndada_dpu_flush_poll_us(', 'static bool\nflush_taken(')
        (dest/'nx_poll.inc').write_text(orig.replace('dada_dpu_flush_poll_us','nx_poll_us'))
    shutil.copyfile(work/'test_display.c',dest/'test_display.c')

if __name__=='__main__':
    emit(Path(sys.argv[1]),work/'display-tests')
