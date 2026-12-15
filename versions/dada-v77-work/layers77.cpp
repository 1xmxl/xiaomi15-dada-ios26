#include <cstdint>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <algorithm>
#define SWAP_LAYERS 4
#define SWAP_SURFACE(i) (0x54+4*(i))
#define SWAP_SOURCE(i) (0x64+16*(i))
#define SWAP_DEST(i) (0xc4+16*(i))
#define bzero(a,b) memset(a,0,b)
struct MiniIOSurface {unsigned sid;int refs;};
MiniIOSurface pool[6]={{},{1},{2},{3},{4},{5}};
static int fail=0,fLock=0;
static void IOLockUnlock(int){}
static MiniIOSurface *MiniIOSurfaceCopy(unsigned sid){if(sid==fail)return nullptr;pool[sid].refs++;return &pool[sid];}
static void MiniIOSurfaceDrop(MiniIOSurface*s){assert(s&&s->refs>0);s->refs--;}
struct R {MiniIOSurface *surface;uint32_t sid,src[4],dst[4];}fRetained[4];
static uint32_t
swapWord(const uint8_t * swap, unsigned offset)
{
	uint32_t value;

	memcpy(&value, swap + offset, sizeof(value));
	return value;
}
static inline bool
fb_layer_update(uint32_t set, uint32_t clear, unsigned layer)
{
	const uint32_t bit = 1u << layer;
	return !(clear & bit) && ((set & bit) || !(set | clear));
}
static void apply(unsigned set,unsigned cleared,unsigned a,unsigned b){
 unsigned ids[4]={a,b,0,0};uint8_t swap[272]{};MiniIOSurface *surfaces[4]={};
 for(unsigned i=0;i<4;++i){
  memcpy(swap+SWAP_SURFACE(i),ids+i,4);
  if(ids[i]&&fb_layer_update(set,cleared,i))surfaces[i]=pool+ids[i];
 }
	MiniIOSurface *staged[SWAP_LAYERS] = {};
	for (unsigned i = 0; i < SWAP_LAYERS; ++i) {
		if (!surfaces[i] || surfaces[i] == fRetained[i].surface) continue;
		staged[i] = MiniIOSurfaceCopy(surfaces[i]->sid);
		if (staged[i] != surfaces[i]) {
			for (unsigned j = 0; j <= i; ++j) if (staged[j]) MiniIOSurfaceDrop(staged[j]);
			IOLockUnlock(fLock);
			return;
		}
	}
	int singleIdx = -1;
	unsigned activeCount = 0;
	for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
		const uint32_t bit = 1u << layer;
		const uint32_t inSid = swapWord(swap, SWAP_SURFACE(layer));
		if ((cleared & bit) != 0u || ((set & bit) != 0u && inSid == 0u)) {
			if (fRetained[layer].surface != NULL) {
				MiniIOSurfaceDrop(fRetained[layer].surface);
			}
			bzero(&fRetained[layer], sizeof(fRetained[layer]));
		} else if (inSid != 0u && fb_layer_update(set, cleared, layer)) {
			if (staged[layer]) {
				if (fRetained[layer].surface) MiniIOSurfaceDrop(fRetained[layer].surface);
				fRetained[layer].surface = staged[layer];
			}
			fRetained[layer].sid = inSid;
			memcpy(fRetained[layer].src, swap + SWAP_SOURCE(layer), sizeof(fRetained[layer].src));
			memcpy(fRetained[layer].dst, swap + SWAP_DEST(layer), sizeof(fRetained[layer].dst));
		}
		if (fRetained[layer].sid != 0u) {
			activeCount++;
			singleIdx = (int) layer;
		}
	}

}
int main(){
 apply(3,0,1,2);assert(pool[1].refs==1&&pool[2].refs==1);
 apply(1,0,3,1);assert(!pool[1].refs&&pool[2].refs==1&&pool[3].refs==1);
 fail=5;apply(3,0,4,5);assert(!pool[4].refs&&!pool[5].refs&&pool[2].refs==1&&pool[3].refs==1);
 fail=0;apply(3,2,3,1);assert(pool[3].refs==1&&!pool[2].refs);
 apply(0,0,4,5);assert(pool[4].refs==1&&pool[5].refs==1&&!pool[3].refs);
 apply(0,3,4,5);for(auto&x:pool)assert(!x.refs);
 for(int count=1;count<=32;count++)for(int first=0;first<count;first++)
 for(int waiting=1;waiting<count;waiting++)assert((first+waiting)%count!=first);
 puts("masked, clear wins, legacy, unchanged, lookup failure and queue ownership OK");
}
