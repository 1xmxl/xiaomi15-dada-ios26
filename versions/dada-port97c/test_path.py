from pathlib import Path as P
import re,sys,json,hashlib,subprocess as sp
w=P.cwd()
s=P('apfs_vfsops.c').read_text()
n=P('apfs_vnops.c').read_text()
def cut(a,b):
 i=s.index(a)
 return s[i:s.index(b,i)]
c=r'''#include <stdio.h>
#include <errno.h>
#include <string.h>
#include <stdint.h>
#include <assert.h>
#define APFS_SYNTH_MAX 64
#define APFS_ROOT_DIR_INO_NUM 2
#define D96_CC_BASE 1000
#define D96_CC_COUNT 4
#define DT_DIR 4
struct apfs_inode {int pad;};
struct apfs_synth {uint64_t parent,id; char name[96];};
struct apfs_mount {struct apfs_synth *am_synth;uint32_t am_nsynth;int am_vol;};
static int flags;
void loader_log_line(const char *s){}
int PE_parse_boot_argn(const char *s,uint32_t *out,size_t size){
 int bb=!strcmp(s,"bb");
 *out=bb?1:5;
 if(flags&(bb?1:2))*out=0;
 return !(flags&(bb?4:8));
}
int apfs_lookup(int *v,uint64_t parent,const char *name,size_t len,uint64_t *id,uint8_t *dt){
 assert(strlen(name)==len);
 *id=parent+1; *dt=DT_DIR;
 if(parent==2){assert(!strcmp(name,"private"));if(flags&16)*dt=1;return flags&32?ENOENT:0;}
 if(parent==3){assert(!strcmp(name,"preboot"));if(flags&64)*dt=1;return flags&128?ENOENT:0;}
 assert(parent==4&&len==96);
 return flags&256?0:flags&512?EIO:ENOENT;
}
int apfs_inode_get(int*v,uint64_t id,struct apfs_inode*i){return flags&1024?0:ENOENT;}
'''
c+=cut('#define D97C_LINK','\n}')+'\n}\n'
c+=cut('const struct apfs_synth *\napfs_synth_find','\n}')+'\n}\n'
c+=cut('static void\nd97c_preboot','\n}')+'\n}\n'
c+=r'''
int main(void){
 for(flags=0;flags<8192;flags++){
  struct apfs_synth sy[64]={{4,1000,"known"}};
  struct apfs_mount m={flags&2048?NULL:sy,flags&4096?64:4,0};
  unsigned before=m.am_nsynth;
  d97c_preboot(&m);assert(m.am_nsynth==before+(!flags));
  assert(!strcmp(sy->name,"known"));
  if(flags)continue;
  assert(strlen(D97C_NAME)==96&&strlen(D97C_TARGET)==105);
  assert(apfs_synth_find(&m,4,D97C_NAME,96)==&sy[4]);
  assert(!apfs_synth_find(&m,3,D97C_NAME,96));
  assert(!apfs_synth_find(&m,4,D97C_NAME,95));
  assert(apfs_synth_find(&m,4,"known",5)==sy);
  d97c_preboot(&m);assert(m.am_nsynth==5);
 }
 puts("PASS 8192 mount combinations, existing paths, errors, id, length and parent");
}
'''
P('tmp/check.c').write_text(c)
sp.run([sys.executable,'-m','ziglang','cc','-Wall','-Werror','-O2','-UNDEBUG','tmp/check.c','-o','tmp/check.exe'],check=True)
sp.run(['tmp/check.exe'],check=True)
sys.path.insert(0,'F:/dada-port96d')
from inspect_cc import ctx,apfs
manifest=json.loads((w.parent/'dada-port96k/verified96k.json').read_bytes())
key=(b'redwood'+bytes(41)).hex().upper()
assert all('#define D97C_NAME "'+key+'"' in txt for txt in (s,n))
assert 'return uiomove(target, (int)(sizeof(target) - 1U)' in n
d=apfs.Container(P('F:/15-ios-2/system-mesh-native.apfs'))
v,=d.volumes()
i=apfs.ROOT_DIR_INO_NUM
for name in ['private','preboot']:
 i,=[x[1] for x in v.dir_entries(i) if x[0]==name and x[2]==4]
assert all(x[0].casefold()!=key.casefold() for x in v.dir_entries(i))
assert any(x[0]=='Cryptexes' for x in v.dir_entries(i))
d.close()
ram=ctx['unpack'](w/'internal/dada97c-bridge-a.bin')['ramdisk']
f,_,_=ctx['read_inventory'](ram,w/'tmp/readback.apfs')
assert len(f)==881 and len(manifest['files'])==27
for file,sha in manifest['files'].items():
 x=f[manifest['firmware_path']+'/'+file]
 assert x[0]==0o100444 and hashlib.sha256(x[3]).hexdigest()==sha
logs=P((w.parent/'dada-port97b/bridge-session-97b.txt').read_text().strip())
assert any(b'stage0dsu: the system volume is the root, this image on /redwood' in p.read_bytes() and ('/redwood/'+key).encode() in p.read_bytes() for p in logs.glob('*.log'))
print('PASS actual mount path, empty target slot on System, Cryptexes kept, 27/27 Mav25 files in RAM disk')
