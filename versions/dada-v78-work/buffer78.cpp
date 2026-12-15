#include <cassert>
#include <cstdint>
#include <cstdio>
#include <random>
#include <algorithm>
struct Resource{
 int released=0;
 void release(){assert(++released==1);}
 uint8_t*getBytesNoCopy(){return nullptr;}
};
using MiniIOSurface=Resource;using IOMemoryDescriptor=Resource;using IOMemoryMap=Resource;
struct gpu_zpool_batch{};
#define OSDynamicCast(T,x) (x)
#define IOLog(...) ((void)0)
#define GPU_BUFFER_HOST 128
#define NSEC_PER_SEC 1
void nanoseconds_to_absolutetime(uint64_t a,uint64_t*b){*b=a;}
void MiniIOSurfaceDrop(Resource*r){r->release();}
int gGPUKeep=1;
bool redwood_gpu_ready(){return true;}
bool hakios_dada_gpu_ready(){return true;}
bool gpuZeroPoolStage(...){return false;}
void dada_gpu_unmap_deferred(uint64_t,uint64_t){}
void redwood_gpu_unmap(uint64_t,uint64_t){}
unsigned freed;
void redwood_gpu_address_free(uint64_t,uint64_t){freed++;}
void dada_gpu_tlb_flush(){}
uint64_t tick=1000;
uint64_t mach_absolute_time(){return tick;}
uint32_t pendingTicket=0,calls=0;
bool redwood_gpu_done(uint32_t ticket){calls++;return !pendingTicket||ticket!=pendingTicket;}
struct gpu_buffer {
	uint64_t                        generation;
	IOMemoryDescriptor *            memory;         /* NULL: this handle is free */
	uint8_t *                       kernel;         /* where it is in the kernel */
	MiniIOSurface *                 surface;        /* whose memory it is, when not its own */
	uint64_t                        address;        /* the GPU's for it */
	uint64_t                        size;
	uint32_t                        flags;
	uint32_t                        seed;           /* the surface's when it was last pushed out of the cache, */
	uint64_t                        pushed;         /* ... and when that was */
	bool                            seen;           /* by the program: mapped, and from then on written by it */
	uint16_t                        nextSurface;    /* per-client hash chain, 1-based handles */
	uint32_t                        fence;          /* the last submission that names it (0: none has) */
	uint64_t                        flushSize;      /* what of it is pushed out of the cache, when not all (0: all) */
	IOMemoryMap *                   map;            /* a kRedwoodHost buffer's pages in the kernel (for the cache pushes) */
};

/*
 * A buffer given back while the GPU is still at it: its memory and its place in the GPU's
 * address space are kept until the submission is done, and nobody waits for that. (A window
 * server that makes a surface for every frame gives the last frame's back while the GPU draws
 * this one: waiting there, for all the GPU had been given, cost it some five milliseconds a
 * frame.)
 */
struct gpu_left {
	IOMemoryDescriptor *            memory;
	IOMemoryMap *                   map;            /* gpu_buffer's */
	MiniIOSurface *                 surface;
	uint64_t                        address, size;
	uint32_t                        fence, flags;
};
#define GPU_LEFT                64

/*
 * A buffer of the program's own given back, and done with: kept, memory and place in the GPU's
 * address space, for the next one of the same size and kind. CoreAnimation makes a new texture to
 * draw a blur into for every frame of an animation with one (Search: 1082 x 1226, 6 MB with Mesa's
 * rounding), and gives them back only later, a score at a time; Mesa keeps what is given back for
 * a second and then lets it go. Each made afresh here took 2 to 3.5 ms of the window server's frame
 * (memory got, cleared, made write-combined, and entered page by page into the GPU's address
 * space). A buffer kept is given again as it is, not cleared: it was the same program's (Mesa's own
 * cache gives buffers back the same way). At most GPU_KEPT_BYTES are kept (the one kept longest
 * makes way), none for longer than GPU_KEPT_SECONDS. rc.jobs.fps, Search: 8 such textures made
 * slowly instead of 77, the window server's frames drawn in 6.8 ms instead of 9.3-10 (median).
 */
struct gpu_kept {
	IOMemoryDescriptor *            memory;         /* NULL: this place is free */
	uint8_t *                       kernel;
	uint64_t                        address, size, since;
	uint32_t                        flags;
};
#define GPU_KEPT                96
#define GPU_KEPT_BYTES          (256ull << 20)
#define GPU_KEPT_SECONDS        60              /* a buffer not asked for again in so long is let go */
#define GPU_KEEP_FROM           (16u << 10)    /* bytes: smaller ones are not worth it */

struct Client{
 gpu_kept fKept[GPU_KEPT]={};
 gpu_left fLeft[GPU_LEFT]={};
 unsigned fLeftCount=0,fBufferCount=0,unindexed=0,waited=0;
 uint64_t fKeptBytes=0,fBufferBytes=0,probes=0;
 bool replace=false,finish=false;
 gpu_buffer slot={};Resource next;
 void dropKeptDeferred(gpu_kept*k,gpu_zpool_batch*){assert(k&&k->memory);k->memory=nullptr;fKeptBytes-=k->size;}
 void unindexSurface(gpu_buffer*b){assert(b==&slot&&b->surface);unindexed++;}
 bool gpuWait(uint32_t ticket,uint64_t ms){
  assert(ticket==pendingTicket&&ms==1000&&!slot.memory&&!slot.surface&&!slot.map);
  waited++;
  if(replace){slot={};slot.memory=&next;slot.size=64;slot.generation=2;fBufferCount++;fBufferBytes+=64;}
  if(finish)pendingTicket=0;
  return finish;
 }
bool keepOld(IOMemoryDescriptor * memory, uint8_t * kernel, uint64_t address, uint64_t size, uint32_t flags,
    struct gpu_zpool_batch * zbatch)
{
	if (flags & GPU_BUFFER_HOST) {
		return false;                   /* the program's own pages: never another's */
	}
	struct gpu_kept * place = NULL;
	bool needTlbFlush = false;

	if (gGPUKeep == 0 || size < GPU_KEEP_FROM || size > GPU_KEPT_BYTES / 2 || memory == NULL ||
	    (kernel == NULL && OSDynamicCast(IOBufferMemoryDescriptor, memory) == NULL)) {
		return false;
	}
	for (;;) {
		struct gpu_kept * oldest = NULL;

		place = NULL;
		for (uint32_t i = 0; i < GPU_KEPT; i++) {
			++probes;if (fKept[i].memory == NULL) {
				place = place != NULL ? place : &fKept[i];
			} else if (oldest == NULL || fKept[i].since < oldest->since) {
				oldest = &fKept[i];
			}
		}
		if (place != NULL && fKeptBytes + size <= GPU_KEPT_BYTES) {
			break;
		}
		dropKeptDeferred(oldest, zbatch);
		needTlbFlush = true;
	}
	if (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {
		dada_gpu_tlb_flush();
	}
	place->memory = memory;
	place->kernel = kernel != NULL ? kernel : (uint8_t *) OSDynamicCast(IOBufferMemoryDescriptor, memory)->getBytesNoCopy();
	place->address = address;
	place->size = size;
	place->flags = flags;
	place->since = mach_absolute_time();
	fKeptBytes += size;
	return true;
}
gpu_kept *findOld(uint64_t began, uint64_t size, uint32_t flags){gpu_zpool_batch zbatch={};bool needTlbFlush=false;
struct gpu_kept * found = NULL;
	uint64_t old;

	nanoseconds_to_absolutetime(GPU_KEPT_SECONDS * NSEC_PER_SEC, &old);
	for (uint32_t i = 0; i < GPU_KEPT; i++) {
		++probes; struct gpu_kept * k = &fKept[i];

		if (k->memory != NULL && began - k->since > old) {
			dropKeptDeferred(k, &zbatch);
			needTlbFlush = true;
		}

		if (k->memory != NULL && k->size == size && k->flags == flags && (found == NULL || k->since > found->since)) {
			found = k;
		}
	}
	return found;}
bool keep(IOMemoryDescriptor * memory, uint8_t * kernel, uint64_t address, uint64_t size, uint32_t flags,
    struct gpu_zpool_batch * zbatch)
{
	if (flags & GPU_BUFFER_HOST) {
		return false;                   /* the program's own pages: never another's */
	}
	struct gpu_kept * place = NULL;
	bool needTlbFlush = false;

	if (gGPUKeep == 0 || size < GPU_KEEP_FROM || size > GPU_KEPT_BYTES / 2 || memory == NULL ||
	    (kernel == NULL && OSDynamicCast(IOBufferMemoryDescriptor, memory) == NULL)) {
		return false;
	}
	for (;;) {
		struct gpu_kept * oldest = NULL;

		place = NULL;
		for (uint32_t i = 0; i < GPU_KEPT; i++) {
			++probes;if (fKept[i].memory == NULL) {
				if (!place) place = &fKept[i];
				/* Keep first-free ordering. No oldest candidate needed
				 * unless there is pressure on the byte or slot budget. */
				if (fKeptBytes + size <= GPU_KEPT_BYTES) break;
			} else if (oldest == NULL || fKept[i].since < oldest->since) {
				oldest = &fKept[i];
			}
		}
		if (place != NULL && fKeptBytes + size <= GPU_KEPT_BYTES) {
			break;
		}
		dropKeptDeferred(oldest, zbatch);
		needTlbFlush = true;
	}
	if (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {
		dada_gpu_tlb_flush();
	}
	place->memory = memory;
	place->kernel = kernel != NULL ? kernel : (uint8_t *) OSDynamicCast(IOBufferMemoryDescriptor, memory)->getBytesNoCopy();
	place->address = address;
	place->size = size;
	place->flags = flags;
	place->since = mach_absolute_time();
	fKeptBytes += size;
	return true;
}
gpu_kept *find(uint64_t began, uint64_t size, uint32_t flags){gpu_zpool_batch zbatch={};bool needTlbFlush=false;
struct gpu_kept * found = NULL;
	uint64_t old;

	/* began predates the lock. Another thread may have returned a BO
	 * later. Unsigned subtraction must not evict that fresh entry. */
	nanoseconds_to_absolutetime(GPU_KEPT_SECONDS * NSEC_PER_SEC, &old);
	for (uint32_t i = 0; fKeptBytes != 0 && i < GPU_KEPT; i++) {
		++probes; struct gpu_kept * k = &fKept[i];

		if (k->memory != NULL && began > k->since && began - k->since > old) {
			dropKeptDeferred(k, &zbatch);
			needTlbFlush = true;
		}

		if (k->memory != NULL && k->size == size && k->flags == flags && (found == NULL || k->since > found->since)) {
			found = k;
		}
	}
	return found;}

void reapOld(struct gpu_zpool_batch * zbatch)
{
	bool needTlbFlush = false;
	for (uint32_t i = 0; i < fLeftCount;) {
		struct gpu_left * left = &fLeft[i];

		if (redwood_gpu_ready() && !redwood_gpu_done(left->fence)) {
			i++;
			continue;
		}
		if (left->surface == NULL && redwood_gpu_ready() &&
		    keep(left->memory, NULL, left->address, left->size, left->flags, zbatch)) {
			left->memory = NULL;
		} else if (redwood_gpu_ready()) {
			if (hakios_dada_gpu_ready()) {
				dada_gpu_unmap_deferred(left->address, left->size);
				needTlbFlush = true;
			} else {
				redwood_gpu_unmap(left->address, left->size);
			}
			redwood_gpu_address_free(left->address, left->size);
		}
		if (left->map != NULL) {
			left->map->release();
			left->map = NULL;
		}
		if (left->memory != NULL) {
			if (left->surface == NULL && gpuZeroPoolStage(zbatch, left->memory, left->size, left->flags)) {
				left->memory = NULL;
			} else {
				left->memory->release();
			}
		}
		if (left->surface != NULL) {
			MiniIOSurfaceDrop(left->surface);
		}
		*left = fLeft[--fLeftCount];
	}
	if (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {
		dada_gpu_tlb_flush();
	}
}
void reap(struct gpu_zpool_batch * zbatch)
{
	bool needTlbFlush = false;
	uint32_t pending = 0;
	for (uint32_t i = 0; i < fLeftCount;) {
		struct gpu_left * left = &fLeft[i];

		/* Defer all buffers sharing a pending ticket to the next pass.
		 * Forget the sample on return. Never infer success from it. */
		if ((pending != 0 && pending == left->fence) ||
		    (redwood_gpu_ready() && !redwood_gpu_done(left->fence))) {
			pending = left->fence;
			i++;
			continue;
		}
		if (left->surface == NULL && redwood_gpu_ready() &&
		    keep(left->memory, NULL, left->address, left->size, left->flags, zbatch)) {
			left->memory = NULL;
		} else if (redwood_gpu_ready()) {
			if (hakios_dada_gpu_ready()) {
				dada_gpu_unmap_deferred(left->address, left->size);
				needTlbFlush = true;
			} else {
				redwood_gpu_unmap(left->address, left->size);
			}
			redwood_gpu_address_free(left->address, left->size);
		}
		if (left->map != NULL) {
			left->map->release();
			left->map = NULL;
		}
		if (left->memory != NULL) {
			if (left->surface == NULL && gpuZeroPoolStage(zbatch, left->memory, left->size, left->flags)) {
				left->memory = NULL;
			} else {
				left->memory->release();
			}
		}
		if (left->surface != NULL) {
			MiniIOSurfaceDrop(left->surface);
		}
		*left = fLeft[--fLeftCount];
	}
	if (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {
		dada_gpu_tlb_flush();
	}
}
void freeBuffer(struct gpu_buffer * b, struct gpu_zpool_batch * zbatch, bool deferTlb)
{
	bool busy = redwood_gpu_ready() && b->fence != 0 && !redwood_gpu_done(b->fence);

	/* Reclaim completed entries before considering a blocking wait. */
	if (busy && fLeftCount == GPU_LEFT) reap(zbatch);
	if (b->surface != NULL) unindexSurface(b);
	struct gpu_buffer detached;
	if (busy && fLeftCount == GPU_LEFT) {
		/* gpuWait can drop gGPULock. Hand the old resources to this stack
		 * owner first. The handle may be reused while the lock is out. */
		detached = *b;
		b->memory = NULL;
		b->surface = NULL;
		b->map = NULL;
		fBufferCount--;
		fBufferBytes -= detached.size;
		b = &detached;
		busy = !gpuWait(b->fence, 1000);
	}
	if (busy && fLeftCount < GPU_LEFT) {
		struct gpu_left * left = &fLeft[fLeftCount++];

		left->memory = b->memory;
		left->map = b->map;
		left->surface = b->surface;
		left->address = b->address;
		left->size = b->size;
		left->fence = b->fence;
		left->flags = b->flags;
	} else {
		if (busy) {
			static uint32_t said;

			/* The GPU may still write. A splash surface's memory owns only
			 * its metadata page. Preserve the actual mapping, backing and
			 * surface reference on this terminal timeout, as for fLeft
			 * entries at client close. Never recycle its display slot. */
			if (said++ < 8) {
				IOLog("RedwoodGPU: the GPU is not done with what it was given: a buffer of %llu bytes stays its own\n", b->size);
			}
		} else if (!deferTlb && b->surface == NULL && redwood_gpu_ready() &&
		    keep(b->memory, b->kernel, b->address, b->size, b->flags, zbatch)) {
			b->memory = NULL;               /* (now the kept one's) */
		} else if (redwood_gpu_ready()) {
			if (deferTlb && hakios_dada_gpu_ready()) {
				dada_gpu_unmap_deferred(b->address, b->size);
			} else {
				redwood_gpu_unmap(b->address, b->size);
			}
			redwood_gpu_address_free(b->address, b->size);
		}
		if (!busy && b->map != NULL) {
			b->map->release();
			b->map = NULL;
		}
		if (!busy && b->memory != NULL) {
			if (b->surface == NULL && gpuZeroPoolStage(zbatch, b->memory, b->size, b->flags)) {
				b->memory = NULL;
			} else {
				b->memory->release();
			}
		}
		if (!busy && b->surface != NULL) {
			MiniIOSurfaceDrop(b->surface);
		}
	}
	if (b == &detached) return;
	b->memory = NULL;
	b->surface = NULL;
	fBufferCount--;
	fBufferBytes -= b->size;
}
};
int main(){
 Resource memory;
 Client a,b;
 std::mt19937 g(78);
 for(unsigned n=0;n<150000;n++){
  tick+=g()%3;
  auto size=16384ull<<(g()%((n&32768)?13:4));uint32_t flags=g()%3;
  if(g()%3){
   assert(a.keepOld(&memory,nullptr,n,size,flags,nullptr)==b.keep(&memory,nullptr,n,size,flags,nullptr));
  }else{
   auto i=a.findOld(tick,size,flags),j=b.find(tick,size,flags);
   assert((!i&&!j)||(i&&j&&i-a.fKept==j-b.fKept));
   if(i){a.dropKeptDeferred(i,nullptr);b.dropKeptDeferred(j,nullptr);}
  }
  assert(a.fKeptBytes==b.fKeptBytes);
  for(int k=0;k<GPU_KEPT;k++){
   auto x=a.fKept[k],y=b.fKept[k];assert(x.memory==y.memory&&x.since==y.since&&x.size==y.size&&x.address==y.address);
  }
 }
 printf("150000 paired pool operations, identical choices, slot probes %llu -> %llu\n",(unsigned long long)a.probes,(unsigned long long)b.probes);
 a={};b={};
 a.keepOld(&memory,nullptr,1,16384,0,nullptr);b.keep(&memory,nullptr,1,16384,0,nullptr);
 assert(!a.findOld(tick-1,16384,0)&&b.find(tick-1,16384,0)&&b.find(tick+60,16384,0)&&!b.find(tick+61,16384,0));
 puts("fresh concurrent insert preserved, boundary 60 kept, 61 expired");
 gGPUKeep=0;
 for(unsigned count=1;count<=64;count++){
  Client x,y;
  Resource l[64],r[64];
  pendingTicket=19;
  x.fLeftCount=y.fLeftCount=count;
  for(unsigned i=0;i<count;i++){x.fLeft[i].memory=l+i;y.fLeft[i].memory=r+i;x.fLeft[i].fence=y.fLeft[i].fence=19;}
  calls=0;x.reapOld(nullptr);assert(calls==count&&x.fLeftCount==count);
  calls=0;y.reap(nullptr);assert(calls==1&&y.fLeftCount==count);
  pendingTicket=0;x.reapOld(nullptr);y.reap(nullptr);
  assert(!x.fLeftCount&&!y.fLeftCount);
  for(unsigned i=0;i<count;i++)assert(l[i].released&&r[i].released);
 }
 puts("1..64 identical pending tickets each checked once per pass, next pass releases all completed entries");
 for(int k=0;k<128;k++){
  Client c;Resource mem,map,surf,slots[64];
  bool withSurf=k&1,withMap=k&2,full=k&4,room=k&8,ready=k&16;
  c.replace=k&32;c.finish=k&64;
  c.fBufferCount=1;c.fBufferBytes=4096;c.slot.generation=1;
  c.slot.memory=&mem;c.slot.size=4096;c.slot.fence=7;
  if(withMap)c.slot.map=&map;
  if(withSurf)c.slot.surface=&surf;
  pendingTicket=ready?0:7;
  c.fLeftCount=full?64:63;
  for(unsigned i=0;i<c.fLeftCount;i++){c.fLeft[i].fence=(room&&i==0)?5:7;c.fLeft[i].memory=slots+i;}
  c.freeBuffer(&c.slot,nullptr,false);
  bool waits=!ready&&full&&!room,replace=waits&&c.replace,done=ready||(waits&&c.finish);
  assert(c.unindexed==withSurf&&c.waited==waits);
  assert(c.fBufferCount==replace&&c.fBufferBytes==(replace?64:0));
  assert(c.slot.memory==(replace?&c.next:nullptr)&&!c.next.released);
  assert(mem.released==done&&map.released==(withMap&&done)&&surf.released==(withSurf&&done));
  assert(c.fLeftCount<=64);
  pendingTicket=0;c.reap(nullptr);assert(!c.fLeftCount);
  bool pinned=waits&&!c.finish;
  assert(mem.released==!pinned&&surf.released==(withSurf&&!pinned)&&map.released==(withMap&&!pinned));
  for(int i=0;i<(full?64:63);i++)assert(slots[i].released);
 }
 puts("128 close cases incl. full, reclaimable, timeout, completion, handle reuse, mapping and display slot lifetime passed");
}
