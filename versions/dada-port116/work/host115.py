"""Exercise production functions in independent simulated kernel/UEFI lifetimes."""
from pathlib import Path
import re
from build_vm import build
from flow_report import samples112
w=Path(__file__).resolve().parent
b=w.parent
t=b/'host115'
t.mkdir(exist_ok=True)
files=[w/n for n in ('sample112.h','stats113.h','gate112.h','top111.h','pref115.h','disk115.h','dada_window.h','dada_ranges.h','test115.c')]
def save(name,data):
    (t/name).write_text(data,encoding='utf8',newline='\n')
    files.append(t/name)
def func(s,sig):
    a=s.index(sig)
    return s[a:s.index('\n}',a)+2]+'\n'
d=(b/'dada115.c').read_text('utf8')
save('crc115.inc',func(d,'static uint32_t\nufs_crc32('))
save('prepare115.inc',func(d,'static void\nprepare_secondary_cpu_entry('))
rom=(w/'autoboot115.inc').read_text('utf8')
save('auto115.inc',rom[rom.index('static int read_rom115('):])
assert d.count('prepare_secondary_cpu_entry();')==2 and 'prepare_secondary_cpu_entry();\n\t\t\tjump_to_kernel' in d
assert 'int requested115=mode115(pi->cmdline)' in d and 'block_start(native115)' in d
assert 'stamp115(&bp->flags,&bp->reserved,block_buffer,BLOCK115)' in d
s=(b/'src/dada_vm.inc').read_text('utf8')
f=func(s,'static void\ndada_release_extra_pages(')
names=['release_case_'+str(i) for i in range(21)]
save('wired115.inc',''.join(f.replace('dada_release_extra_pages',n) for n in names)+'static void (*release115[])(void)={'+','.join(names)+'};\n')
r=(b/'src/osfmk/arm64/loader_return.c').read_text('utf8')
pair=re.search(r'MB\(memorystatus_get_idle_exit_page_shortage_threshold\(\)\), MB\(memorystatus_get_critical_page_shortage_threshold\(\)\)',r)
assert pair and 'memorystatus_available_pages_critical_base' not in r
save('jetsam115.inc','static void jetsam115(char *dst,size_t n){snprintf(dst,n,"%u %u",'+pair[0]+');}\n')
source=(b/'activity/inject26.c').read_text('utf8')
assert 'if(name && !strcmp(name,"Preferences")){ if(second112())preferences115();return; }' in source
assert 'trim113(' not in (w/'pref115.inc').read_text('utf8')
x='D112 S p=777 t=272 r=1 n=1 h=0 proc=Preferences phase=2'
y='D112 S p=777 t=272 r=1 n=2 h=a pref=0 f=0 libsystem_kernel.dylib+3 CoreBluetooth+770e4'
assert list(samples112('\n'.join([x,y,x,y])))==[x,y]
print(build(files,r'''
set -eu
for cc in gcc clang-14; do
 $cc -std=gnu11 -O1 -g -Wall -Wextra -Werror -no-pie -pthread -fsanitize=address,undefined -fno-sanitize-recover=all test115.c -o test115
 echo "$cc ASan UBSan"
 ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 ./test115
done
gcc -std=gnu11 -O1 -g -no-pie -pthread -fsanitize=thread test115.c -o t115
n=0
while :; do
 if TSAN_OPTIONS=halt_on_error=1 ./t115 > ts.log 2>&1;then cat ts.log;break;else rc=$?;fi
 n=$((n+1))
 if [ "$n" -ge 12 ] || ! grep -q 'unexpected memory mapping' ts.log;then cat ts.log;exit "$rc";fi
done
echo 'PASS V115 GCC/Clang ASan UBSan + GCC TSan' > ok
''',['ok'])['ok'].decode())
