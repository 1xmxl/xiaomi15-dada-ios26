#include <cstdint>
#include <cstdio>
#include <cassert>
#include <initializer_list>
struct MiniIOSurface{
 uint32_t sid,drawn;int splashSlot;struct {unsigned bytesPerRow,width,height;}info;
};
MiniIOSurface item{1,9,0,{4864,1206,2670}},*fScanLiveSurface;
unsigned fScanChangedBeforeKick,fScanChangedDuringKick,refs,uses,flips;
bool fGraphics=true,success,mutate;
int kPEGraphicsMode;
static void PE_initialize_console(void*,int){}
MiniIOSurface *MiniIOSurfaceCopy(uint32_t sid){assert(sid==1);++refs;return &item;}
void MiniIOSurfaceDrop(MiniIOSurface*){assert(refs);refs--;}
void MiniIOSurfaceSetKernelUse(MiniIOSurface*,int n){uses+=n;}
bool hakios_dada_scanout_present_slot(int,unsigned,unsigned,unsigned){
 ++flips;if(mutate)item.drawn+=2;return success;
}
bool attempt(MiniIOSurface*s,bool *defer,uint32_t prepared){
		MiniIOSurface * held = NULL;
		if (fScanLiveSurface != s) {
			held = MiniIOSurfaceCopy(s->sid);
			if (held != s) {
				if (held != NULL) MiniIOSurfaceDrop(held);
				return false;
			}
			MiniIOSurfaceSetKernelUse(held, 1);
		}
		if (!fGraphics) {
			PE_initialize_console(NULL, kPEGraphicsMode);
			fGraphics = true;
		}
		/* Never publish a surface acquired for a different draw. A new render
		 * after the CPU mask was applied may also have overwritten that mask.
		 * Leave the last complete frame live and wait for the producer's swap. */
		const uint32_t current = __atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE);
		*defer = current != prepared;
		if (*defer) ++fScanChangedBeforeKick;
		if (*defer || !hakios_dada_scanout_present_slot(s->splashSlot, s->info.bytesPerRow, s->info.width, s->info.height)) {
			if (held != NULL) {
				MiniIOSurfaceSetKernelUse(held, -1);
				MiniIOSurfaceDrop(held);
			}
			return false;
		}
		if (__atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE) != prepared) ++fScanChangedDuringKick;

 return true;
}
int main(){
 unsigned n=0;
 for(bool live:{false,true})for(bool change:{false,true})for(bool ok:{false,true})
 for(bool between:{false,true})for(uint32_t t:{0u,1u,20u,0xfffffffeu,0xffffffffu}){
  refs=uses=flips=fScanChangedDuringKick=fScanChangedBeforeKick=0;
  item.drawn=change?t+2:t;fScanLiveSurface=live?&item:nullptr;
  success=ok;mutate=between;bool defer=false;
  bool result=attempt(&item,&defer,t);
  assert(defer==change && flips==!change && result==(!change&&ok));
  assert(refs==uses&&refs==(result&&!live));
  assert(fScanChangedBeforeKick==change && fScanChangedDuringKick==(result&&between));n++;
 }
 printf("present: %u cases including wrap, ownership, during-kick observation, failed kick and superseding draw OK\n",n);
}
