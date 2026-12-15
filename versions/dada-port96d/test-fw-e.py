from fat import *
import sys, subprocess as sp, re, shutil
s=P('next/out/redwood_image.c').read_text()
m=P('next/out/hakios_nx789j_modem.c').read_text()
header=r'''
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdbool.h>
#include <string.h>
#include <assert.h>
#include <errno.h>
#define __unused
#define lck_mtx_lock(x)
#define lck_mtx_unlock(x)
#define kalloc_data(n,f) calloc(1,n)
#define kfree_data(p,n) free(p)
#define kalloc_type(t,f) calloc(1,sizeof(t))
#define kfree_type(t,p) free(p)
#define strlcpy(d,s,n) snprintf(d,n,"%s",s)
#define say printf
typedef size_t vm_size_t;
static int slot, fault;
static int PE_parse_boot_argn(const char *k,uint32_t *p,size_t len){*p=slot;return slot!=0;}
static FILE *fp[2];
static int redwood_ufs_read_named(const char *part,uint64_t off,void *buf,size_t n){
 if(fault==3)return EIO;
 int radio=!strncmp(part,"modemfirmware_",14);
 assert(slot==1||slot==2);
 assert(!strcmp(part,radio?(slot==1?"modemfirmware_a":"modemfirmware_b"):(slot==1?"modem_a":"modem_b")));
 if(radio && (fault==1 || (fault==2 && off>0x200000 && n>0x10000)))return EIO;
 assert(fseek(fp[radio],off,SEEK_SET)==0);
 size_t got=fread(buf,1,n,fp[radio]);
 if(got<n)memset((char*)buf+got,0,n-got);
 return 0;
}
'''
body=s[s.index('struct d96_volume {'):s.index('static const uint8_t *\nufs_modem_fat_file')]+s[s.index('#define REDWOOD_MODEM_STREAM_CHUNK'):s.index('/*\n * ---- UFS bluetooth')]
body+='\n'.join(re.findall(r'^#define MPSS_L1_(?:STREAM_CHUNK|MDT_MAX_BYTES).*',m,re.M))+'\n'
body+=m[m.index('struct mdt_phdr32 {'):m.index('static int\nd96_ipa_inventory')]
main=r'''
int main(int argc,char **argv){
 slot=atoi(argv[1]);fault=atoi(argv[2]);
 fp[0]=fopen("tmp/common.img","rb");fp[1]=fopen("tmp/radio.img","rb");
 assert(fp[0]&&fp[1]);
 char part[16];uint64_t bytes=0,fnv=14695981039346656037ULL;
 uint32_t ok=0,failed=0;
 if(slot<1||slot>2){assert(redwood_mpss_fat_info(part,16,0,0,0));return 0;}
 if(fault==3){assert(redwood_modem_fat_info(part,16,0,0,0));fault=0;}
 uint8_t *bounce=malloc(MPSS_L1_STREAM_CHUNK);
 verify_mdt_stream("modem_dtb",0x9b000000,0x80000,bounce,&ok,&failed,&bytes,&fnv);
 verify_mdt_stream("modem",0x8ba00000,0xf600000,bounce,&ok,&failed,&bytes,&fnv);
 verify_mdt_stream("ipa_fws",0x9b090000,0xa000,bounce,&ok,&failed,&bytes,&fnv);
 printf("ok=%u fail=%u bytes=%llu hash=%llx\n",ok,failed,bytes,fnv);
 assert(fault?failed>0:failed==0);
 assert(!redwood_modem_fat_info(part,16,0,0,0));
 assert(!strcmp(part,slot==1?"modem_a":"modem_b"));
 return 0;
}
'''
P('tmp/mock.c').write_text(header+body+main)
sp.run([sys.executable,'-m','ziglang','cc','-O2','-UNDEBUG','tmp/mock.c','-o','tmp/mock.exe'],check=True)
for label,name in [('common','modem'),('radio','modemfirmware')]:
 img=fw/(name+'.img')
 dst=P('tmp/'+label+'.img')
 if not dst.exists():shutil.copyfile(img,dst)
 assert hashlib.sha256(dst.read_bytes()).digest()==hashlib.sha256(img.read_bytes()).digest()
for slot,fault in [(1,0),(2,0),(0,0),(3,0),(1,1),(2,2),(1,3)]:
 print(slot,fault,flush=True)
 sp.run(['tmp/mock.exe',str(slot),str(fault)],check=True)
print('PASS')

