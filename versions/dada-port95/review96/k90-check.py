from pathlib import Path as P
import ctypes as ct,subprocess,json,hashlib
bin=P('C:/Program Files/LLVM/bin')
p=P('hackios-xnu-kernel_annibale_cpufreq.c')
b=p.read_bytes()
j=json.loads(P('hackios-xnu-kernel.json').read_bytes())
assert hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()==next(i['sha'] for i in j['tree'] if i['path'].endswith('/annibale_cpufreq.c'))
c=b.decode()
def fn(name):
 a=c.index('\n'+name+'(')
 return c[a:c.index('\n}',a)+2]
src=r'''/* Offline harness only. iola1999/hackios-xnu-kernel f3f0e7b annibale_cpufreq.c */
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#define os_atomic_load(p,m) (*(p))
#define os_atomic_store(p,v,m) (*(p)=(v))
#define NSEC_PER_MSEC 1000000ull
#define TSENS_GROUPS 2
static uint64_t now;
#define mach_absolute_time() now
#define absolutetime_to_nanoseconds(t,ns) (*(ns)=(t)*NSEC_PER_MSEC)
static uint32_t regs[2][64];
static uintptr_t tsens_base[2];
static const struct {int first,last;} tsens_groups[]={{1,14},{1,6}};
struct tsens_masks {uint32_t raw, expired;};
static struct {uint32_t count,key[16];} perf_domain[2];
static uint32_t returned, reply_words;
static int status_code;
#define tell(...) ((void)0)
#define PERF_LEVEL_GET 8
static int scmi_call(int msg,uint32_t *d,int n,uint32_t *key,uint32_t *words){
 *words=reply_words;*key=returned;return status_code;
}
'''
src+='\n'.join(s for s in c.splitlines() if s.startswith(('#define TSENS_STATUS','#define TSENS_VALID','#define TSENS_STALE_MS','#define TSENS_SENSORS','#define NO_READING')))+'\n'
src+='static uint64_t tsens_seen[TSENS_GROUPS][TSENS_SENSORS];\nstatic bool '+fn('tsens_hottest')+'\nstatic bool '+fn('perf_read_level')+r'''
__declspec(dllexport) int sample(unsigned d,unsigned ms,unsigned a,unsigned b,unsigned *raw,unsigned *expired){
 now=ms;tsens_base[d]=(uintptr_t)&regs[d][0];regs[d][41]=a;regs[d][42]=b;
 int t=NO_READING;struct tsens_masks masks;
 bool valid=tsens_hottest(d,&t,NULL,&masks);
 *raw=masks.raw;*expired=masks.expired;
 return valid?t:NO_READING;
}
__declspec(dllexport) int readkey(unsigned key,unsigned words,int status){
 returned=key;reply_words=words;status_code=status;
 perf_domain[0].count=3; perf_domain[0].key[0]=2;perf_domain[0].key[1]=8;perf_domain[0].key[2]=17;
 unsigned index=100;
 if(!perf_read_level(0,&index))return -1;
 return (int)index;
}
'''
P('k90-offline.c').write_text(src,encoding='utf8')
subprocess.run([bin/'clang.exe','-ffreestanding','-O2','-Wall','-Werror','-c','k90-offline.c','-o','k90-offline.obj'],check=True)
subprocess.run([bin/'lld-link.exe','/dll','/noentry','/nodefaultlib','/out:k90-offline.dll','k90-offline.obj'],check=True)
lib=ct.CDLL(str(P('k90-offline.dll').resolve()))
v=1<<21
tests=[(0,1,0,0,(-10000,0,0)),(0,10,v+1030,v+800,(1030,6,0)),(0,11,0,v+810,(1030,4,0)),(1,11,0,0,(-10000,0,0)),(0,210,0,v+820,(1030,4,0)),(0,211,0,v+820,(820,4,2)),(0,212,v+1050,0,(1050,2,0)),(0,214,v+750,v+760,(760,6,0)),(0,415,0,0,(-10000,0,6))]
for d,ms,a,b,want in tests:
 raw=ct.c_uint();expired=ct.c_uint()
 result=(lib.sample(d,ms,a,b,ct.byref(raw),ct.byref(expired)),raw.value,expired.value)
 assert result==want,(ms,result,want)
keys=[(2,1,0,0),(8,1,0,1),(17,1,0,2),(1,1,0,-1),(8,0,0,-1),(8,1,-1,-1)]
for key,words,st,want in keys:assert lib.readkey(key,words,st)==want
print('K90 offline',j['sha'],'tsens',len(tests),'level',len(keys),'PASS')

