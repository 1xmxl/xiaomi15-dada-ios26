#include <cstdint>
#include <cstring>
#include <cassert>
#include <cstdio>
#define SWAP_LAYERS 4
#include "layers.inc"
int main(){
 for(unsigned set=0;set<16;set++)for(unsigned clr=0;clr<16;clr++)for(unsigned sid=0;sid<16;sid++)for(unsigned old=0;old<16;old++){
  fb_layer_geom in[4]={},base[4]={},out[4]={};
  for(int j=0;j<4;j++){
   if((1<<j)&sid){in[j].sid=j+21;in[j].dst[2]=1206;}
   if((1<<j)&old){base[j].sid=j+11;base[j].dst[2]=1200;}
  }
  uint32_t u,r,c;
  fb_resolve_swap_layers(set,clr,in,base,out,&u,&r,&c);
  assert(!(r&u)&&!(u&c)&&!(r&c));
  for(unsigned j=0;j<4;j++){
   unsigned bit=1u<<j;
   bool cleared=(clr&bit)||((set&bit)&&!(sid&bit));
   bool updated=!cleared&&(sid&bit);
   bool retained=!cleared&&!updated&&(old&bit);
   assert(fb_should_wait_stale_w33(u,j)==updated);
   assert(!!(c&bit)==cleared && !!(r&bit)==retained);
   assert(out[j].sid==(updated?j+21:retained?j+11:0));
   assert(out[j].dst[2]==(updated?1206:retained?1200:0));
   assert(!memcmp(out+j,base+j,sizeof(fb_layer_geom)));
  }
 }
 assert(!fb_handoff_on_close_w35(true,1,2,1).clear_committed);
 assert(fb_handoff_on_close_w35(true,2,2,1).clear_committed);
 assert(fb_handoff_on_claim_w35(1,false).kick_vsync_full_rate);
 assert(!fb_handoff_on_claim_w35(0,false).clear_committed);
 puts("PASS 65536 mask combinations plus foreground client handoff tests");
}
