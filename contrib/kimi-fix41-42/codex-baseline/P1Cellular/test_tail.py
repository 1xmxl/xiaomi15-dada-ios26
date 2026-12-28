"""Run actual IPA defer and end-of-batch code with a mock doorbell."""
import re, sys, tempfile, subprocess
from pathlib import Path
sys.dont_write_bytecode=True
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]/'v97i-dsu-fixed'))
import build_fix40_kernel as base
from dada_ap_ims import apply_ipa
from build_fix33c_ipa_flush_kernel import patch_ipa_flush_only
from build_fix33c_ipa_noarp_kernel import patch_ipa_noarp_only
s=apply_ipa((base.f4.CACHE/'xnu-dada-v97i/bsd/dev/hakios_ipa_v55.c').read_text(),base.r1)
def run(src,fixed):
    macros='\n'.join(re.findall(r'^#define IPA_UL_BATCH_.*',src,re.M))
    decision=src[src.index('static inline bool\nipa_tx_should_defer_db_locked'):]
    decision=decision[:decision.index('\n}')+2]
    tail=src.split('saw_enobufs = true;',1)[1].split('ipa_tx_unlock();',1)[0].split('\n\t\t}\n',1)[1]
    assert 'ipa_tx_flush_ul_batch_locked' in tail
    code='''
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <assert.h>
static struct {unsigned tx_ul_pending_tres,tx_ul_batch_en,tx_slots_in_use;} g_ipa;
static int bells;
static void ipa_tx_flush_ul_batch_locked(void){++bells;g_ipa.tx_ul_pending_tres=0;}
''' + macros+'\n'+decision+'''
static void end_batch(bool batch_err) {
''' + tail + '''
}
int main(void){
    g_ipa.tx_ul_batch_en=1;
    g_ipa.tx_slots_in_use=3;
    assert(!ipa_tx_should_defer_db_locked(2,1360,true));
    assert(!ipa_tx_should_defer_db_locked(1,127,true));
    assert(ipa_tx_should_defer_db_locked(1,128,false));
    g_ipa.tx_ul_pending_tres=1;
    end_batch(false);
    assert(bells==FIXED && g_ipa.tx_ul_pending_tres==1-FIXED);
    g_ipa.tx_ul_pending_tres=1;
    end_batch(true);
    assert(bells==FIXED+1 && !g_ipa.tx_ul_pending_tres);
    end_batch(false);
    assert(bells==FIXED+1);
}
'''
    with tempfile.TemporaryDirectory(dir=here) as tmp:
        exe=Path(tmp)/'test'
        subprocess.run(['clang','-DFIXED='+str(fixed),'-Wall','-Werror','-x','c','-','-o',exe],input=code,text=True,check=True)
        subprocess.run([exe],check=True)
for mode,source,fixed in [('control',s,0),('flush',patch_ipa_flush_only(s),1),('noarp',patch_ipa_noarp_only(s),0)]:
    run(source,fixed)
    print(mode,'PASS')
