from pathlib import Path
from emit_tests import section,work
import shutil,sys

def emit(src):
    out=work/'io-tests'
    out.mkdir(exist_ok=True)
    s=(src/'hakios_dada_wifi.c').read_text(encoding='utf8')
    assert s.count('fw_file_put(image, size, storage);')==3
    assert 'fw_file_put(data, size, storage);' in s
    fw=section(s,'enum dada_fw_storage {','/* DMA memory: the loader')
    i=(src/'redwood_input.c').read_text(encoding='utf8')
    touch=section(i,'static int\ntouch_write(', 'static const struct cdevsw touch_cdevsw')
    (out/'driver.inc').write_text(fw+'\n'+touch,encoding='utf8',newline='\n')
    shutil.copyfile(work/'test_io.c',out/'test_io.c')
if __name__=='__main__':emit(Path(sys.argv[1]))
