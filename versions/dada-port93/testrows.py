from pathlib import Path as P
s=P('MiniIOMobileFramebuffer.cpp').read_text()
code=s[s.index('static constexpr uint32_t kScanoutRowLimit'):s.index('\nvoid\nIOMobileFramebuffer::drawRows(')]
i=s.index('\tif (job->scanout != NULL || job->scanout_mode == 1u)')
b=s[i:s.index('\n\tfor (int32_t y = y0;',i)]
b=b.replace('__asm__ volatile ("dc civac, %0" : : "r" (line) : "memory");','++invalidates;').replace('__asm__ volatile ("dsb sy" ::: "memory");','')
assert '__asm__' not in b
P('rows92.cpp').write_text('''#include <cstdint>
#include <cassert>
#include <cstring>
#include <cstdio>
#include <vector>
static struct {int y0,h;} fIsland={30,110};
static size_t invalidates;
'''+code+'''
void draw(const RowJob*job,int y0,int y1) {
const uint8_t*pixels=job->pixels;uint32_t stride=job->stride;
'''+b+'''
}
int main(){
 constexpr int W=4864,H=2670,L=W*H;
 std::vector<uint8_t> src(L),buf(L),blank(L);
 for(int i=0;i<L;i++) src[i]=(i*31+i/71)%256;
 for(int slot=0;slot<2;++slot){
 RowJob j={};uint32_t n=0;
 j.pixels=src.data();j.stride=W;j.scanoutHistory=&gScanoutRows[slot];j.scanoutCopiedRows=&n;
 auto run=[&](int mode){j.scanout_mode=mode;j.scanout=(mode==1)?nullptr:buf.data();
 for(int k=0;k<4;k++)draw(&j,k*H/4,(k+1)*H/4);};
 buf=blank;invalidates=0;
 if(slot){run(1);assert(n==0 && buf==blank);run(2);}else run(0);
 assert(n==H && buf==src && invalidates==L/64);
 j.scanoutRowsKnown=true;
 for(int i=0;i<5;i++){
 memset(buf.data()+30*W,0,110*W);
 if(i)src[(i==1?0:i==2?H-1:i==3?H/4:H/2)*W+7]^=127;
 invalidates=0;n=0;
 if(slot){run(1);run(2);}else run(0);
 assert(n==110+(i>0) && buf==src && invalidates==L/64);
 }
 j.scanoutHistory=nullptr;buf=blank;run(0);assert(buf==src);
 }
 puts("PASS ordinary/split scanout, two histories, 2670 rows, 4 slices, island refresh, edge changes, one cache pass");
}
''')

