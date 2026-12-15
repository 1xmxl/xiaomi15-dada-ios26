from fat import *
import sys,subprocess as sp
out=P('next/out')
s=(out/'apfs_vnops.c').read_text()
v=(out/'apfs_vfsops.c').read_text()
body=s[s.index('static inline int\nd96_read_file'):s.index('/* The inode record')]
assert v.count('d96_system_jobs(am)')==1 and s.count('error = d96_read_file(')==3
code=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include <errno.h>
#define APFS_SYNTH_BASE 0x0FFFFFFFFFFFF000ULL
#define MIN(a,b) ((a)<(b)?(a):(b))
#include "jobs.h"
struct apfs_inode {uint64_t obj_id;};
struct apfs_vol {char name[32];};
struct apfs_cfile {int x;};
#define apfs_read_file(a,b,c,d,e,f,g) 777
void loader_log_line(const char *x){}
#define APFS_ROOT_DIR_INO_NUM 2
#define APFS_SYNTH_MAX 64
#define DT_DIR 4
#define DT_REG 8
struct apfs_synth { uint64_t parent,id; char name[96]; };
struct apfs_mount { struct apfs_vol am_vol; struct apfs_synth *am_synth; unsigned am_nsynth; };
#define kalloc_data(n,f) calloc(1,n)
#define strlcpy(d,s,n) snprintf(d,n,"%s",s)
static int test_enabled=1, conflict=0;
#define PE_parse_boot_argn(k,p,n) (*(p)=test_enabled)
#define apfs_inode_get(v,i,b) ENOENT
static int apfs_lookup(struct apfs_vol *v,uint64_t parent,const char *name,size_t len,uint64_t *id,uint8_t *dt){
 if(parent<5){*id=parent+1;*dt=DT_DIR;return 0;}
 assert(parent==5);
 if(!strcmp(name,"com.redwood.demo.plist")){*dt=DT_REG;return 0;}
 return conflict?0:ENOENT;
}
'''+body+v[v.index('static void\nd96_system_jobs'):v.index('static int\napfs_mount_common')]+r'''
int main(void){
 struct apfs_mount am={.am_vol={"System"}};
 test_enabled=0;d96_system_jobs(&am);assert(!am.am_nsynth);
 test_enabled=1;conflict=1;d96_system_jobs(&am);assert(!am.am_nsynth);
 conflict=0;d96_system_jobs(&am);assert(am.am_nsynth==4);
 for(int i=0;i<4;i++){
  char path[160];snprintf(path,sizeof(path),"stock/%s",am.am_synth[i].name);
  FILE *f=fopen(path,"rb");assert(f);
  unsigned char a[4096],b[4096]; size_t n=fread(a,1,sizeof(a),f);fclose(f);
  struct apfs_inode ino={am.am_synth[i].id};
  assert(n==cc_job(ino.obj_id)->size);
  for(size_t off=0;off<n+20;off+=17){
   size_t got=9999;
   assert(!d96_read_file(NULL,&ino,NULL,off,b,37,&got));
   assert(got==(off<n?MIN(37,n-off):0));
   if(got)assert(!memcmp(a+off,b,got));
  }
 }
 struct apfs_inode plain={APFS_SYNTH_BASE};
 assert(d96_read_file(NULL,&plain,NULL,0,NULL,0,NULL)==777);
 puts("PASS immutable jobs, duplicate guard, ordinary reads, offsets and EOF");
}
'''
def run(n,code,opts=[]):
 P('tmp/'+n+'.c').write_text(code)
 sp.run([sys.executable,'-m','ziglang','cc','-O2','-UNDEBUG','-Inext/out','-I../dada-port96c/newinc/sys','tmp/'+n+'.c','-o','tmp/'+n+'.exe',*opts],check=True)
 sp.run(['tmp/'+n+'.exe'],check=True)
run('cc',code)
t=P('hakios_nx789j_tftp.c').read_text()
code='#define HAKIOS_TFTP_HOST_TEST\n'+t[:t.index('#ifndef HAKIOS_TFTP_HOST_TEST')]+r'''
#include <assert.h>
static int rd(void *ctx,uint64_t off,void *buf,size_t n){
 FILE *f=ctx;assert(fseek(f,off,SEEK_SET)==0);
 size_t got=fread(buf,1,n,f);if(got<n)memset((char*)buf+got,0,n-got);return 0;
}
int main(void){
 FILE *f=fopen("tmp/radio.img","rb");assert(f);
 struct hakios_fat16_vol v;
 assert(!hakios_fat16_init(&v,rd,f));
 char path[512];unsigned count=0;FILE *paths=fopen("tmp/paths.txt","r");assert(paths);
 while(fgets(path,sizeof(path),paths)){
  path[strcspn(path,"\r\n")]=0;
  uint8_t *buf=NULL;uint32_t size=0,alloc=0;
  int err=hakios_fat16_read_path(&v,path,HAKIOS_TFTP_RO_FILE_MAX,&buf,&size,&alloc);
  if(err){printf("FAIL %d %s\n",err,path);return 1;}
  fwrite(buf,1,size,stdout);hakios_tftp_free_ro_buf(buf,alloc);count++;
 }
 fclose(paths);fclose(f);hakios_fat16_fini(&v);return count?0:1;
}
'''
ref=files(fw/'modemfirmware.img')
cases=[n for n,b in ref.items() if len(b)>0 and (n.endswith(('.mbn','.jsn','.mdt','.txt')) or n.startswith('image/modem_pr/'))]
P('tmp/paths.txt').write_text('\n'.join(cases)+'\n')
code=code.replace('fwrite(buf,1,size,stdout);','fwrite(buf,1,size,outf);').replace('FILE *f=fopen("tmp/radio.img"', 'FILE *outf=fopen("tmp/tftp.bin","wb");FILE *f=fopen("tmp/radio.img"').replace('fclose(paths);','fclose(outf);fclose(paths);')
run('tftp',code)
assert P('tmp/tftp.bin').read_bytes()==b''.join(ref[n] for n in cases)
print('PASS',len(cases),'TFTP paths byte-for-byte')


