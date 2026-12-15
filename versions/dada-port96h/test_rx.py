from pathlib import Path as P
import subprocess as sp,sys,re
s=P('hakios_nx789j_modem.c').read_text()
pre='''#include <stdint.h>
#include <string.h>
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
'''
pre+='\n'.join(re.findall(r'^#define (?:SMEM_HOST_\w+|SMEM_CANARY|SMP2P_MAGIC|SMP2P_VER_1|SMP2P_OFF_NAME|SMP2P_BIT_READY).*',s,re.M))+'\n'
pre+=s[s.index('struct mpss_smem_toc_entry {'):s.index('static const struct mpss_smem_item *\nfind_item_in_list')]
for name in ('mpss_smem_find_item','d96g_snapshot','smp2p_find_entry'):
 i=s.index('\n'+name+'(')
 pre+=s[s.rindex('\n',0,i-1):s.index('\n}',i)+2]+'\n'
pre+=r'''
#define N 65536
static uint8_t b[N];
int main(void){
 struct mpss_smem_toc toc={{'$','T','O','C'},1,1};
 struct mpss_smem_toc_entry e={.offset=4096,.size=32768,.host0=0,.host1=1,.cacheline=64};
 struct mpss_smem_part_hdr hdr={{'$','P','R','T'},0,1,32768,32,32768};
 struct mpss_smem_entry_hdr it={SMEM_CANARY,1,8,0,0,0};
 memcpy(b+N-4096,&toc,sizeof(toc));memcpy(b+N-4096+sizeof(toc),&e,sizeof(e));
 uint32_t off,sz;
 for(unsigned i=1;i<=300;i++){
   off=e.offset+hdr.free_uncached;
   it.item=i; memcpy(b+off,&it,sizeof(it));hdr.free_uncached+=24;
   memcpy(b+e.offset,&hdr,sizeof(hdr));
   assert(mpss_smem_find_item(b,N,i,&sz)==off+16 && sz==8);
 }
 struct mpss_smem_item list[128];assert(smem_scan_items_ro(b,N,e.offset,64,list,128,NULL)==300);
 assert(list[127].item==128);
 assert(!mpss_smem_find_item(b,N,435,&sz) && !sz);
 it.item=435;it.padding_data=1;hdr.free_cached=32768-64-8;
 memcpy(b+e.offset+32768-64,&it,sizeof(it));memcpy(b+e.offset,&hdr,sizeof(hdr));
 assert(mpss_smem_find_item(b,N,435,&sz)==e.offset+hdr.free_cached && sz==7);
 hdr.free_cached++;memcpy(b+e.offset,&hdr,sizeof(hdr));assert(!mpss_smem_find_item(b,N,435,&sz));
 it.size=0xffffffff;memcpy(b+off,&it,sizeof(it));assert(!mpss_smem_find_item(b,N,435,&sz));
 it.size=8;it.padding_header=32;memcpy(b+off,&it,sizeof(it));assert(!mpss_smem_find_item(b,N,435,&sz));
 it.padding_header=0;it.padding_data=9;memcpy(b+off,&it,sizeof(it));assert(!mpss_smem_find_item(b,N,435,&sz));
 it.padding_data=0;memcpy(b+off,&it,sizeof(it));
 e.host0=e.host1=SMEM_HOST_GLOBAL;memcpy(b+N-4096+sizeof(toc),&e,sizeof(e));
 assert(mpss_smem_find_item(b,N,435,&sz)==off+16 && sz==8);
 puts("PASS SMEM 300 uncached IDs, capped inventory, cached and global, malformed lengths");
 struct mpss_smp2p_item w={.magic=SMP2P_MAGIC,.version=257,.local=1,.remote=0,.valid=1},out;
 assert(sizeof(w)==340);
 memcpy(w.entry[0].name,"slave-kernel",13); w.entry[0].value=SMP2P_BIT_READY;
 for(unsigned n=1;n<=16;n++){
   w.total=n;memcpy(b+64,&w,sizeof(w));
   for(unsigned size=0;size<=340;size++){
    int r=d96g_snapshot(b,N,64,size,&out);
    assert((r==0)==(size>=20+n*20));
    if(!r)assert(smp2p_find_entry(&out,"slave-kernel")==0 && out.entry[0].value==2);
   }
 }
 assert(d96g_snapshot(b,N,0,340,&out)==1);
 assert(d96g_snapshot(b,N,N-39,40,&out)==2);
 assert(d96g_snapshot(b,N,0xfffffff0,340,&out)==2);
 w.valid=17;memcpy(b+64,&w,sizeof(w));assert(d96g_snapshot(b,N,64,340,&out)==5);
 w.valid=1;w.local=0;memcpy(b+64,&w,sizeof(w));assert(d96g_snapshot(b,N,64,340,&out)==4);
 w.local=1;w.version=0;memcpy(b+64,&w,sizeof(w));assert(d96g_snapshot(b,N,64,340,&out)==3);
 w.version=257;w.valid=0;memcpy(b+64,&w,sizeof(w));assert(!d96g_snapshot(b,N,64,340,&out));assert(smp2p_find_entry(&out,"slave-kernel")==-1);
 puts("PASS SMP2P 5456 size/count pairs, peer, version, absence, READY, unpublished entries");
}
'''
p=P('tmp/rx.c');p.write_text(pre)
sp.run([sys.executable,'-m','ziglang','cc','-O2','-UNDEBUG',p,'-o','tmp/rx.exe'],check=True)
out=sp.check_output(['tmp/rx.exe'],text=True)
P('rx.log').write_text(out);print(out)

