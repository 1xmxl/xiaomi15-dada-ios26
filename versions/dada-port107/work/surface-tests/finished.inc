#define GPU_ZPOOL_BATCH_MAX     16u

struct gpu_zpool_batch_item {
	IOBufferMemoryDescriptor *      memory;
	uint64_t                        size;
};

struct gpu_finished {
	IOMemoryMap *map;
	IOMemoryDescriptor *memory;
	MiniIOSurface *surface;
};
struct gpu_zpool_batch {
	struct gpu_finished finished[GPU_ZPOOL_BATCH_MAX];
	uint32_t nfinished;
	struct gpu_zpool_batch_item     items[GPU_ZPOOL_BATCH_MAX];
	uint32_t                        count;
};

static inline void
gpuReleaseFinished(struct gpu_finished item)
{
	if (item.map) item.map->release();
	if (item.memory) item.memory->release();
	if (item.surface) MiniIOSurfaceDrop(item.surface);
}

static inline void
gpuFinishLater(struct gpu_zpool_batch *batch, IOMemoryMap *map,
    IOMemoryDescriptor *memory, MiniIOSurface *surface)
{
	if (!map && !memory && !surface) return;
	struct gpu_finished item = { map, memory, surface };
	if (batch && batch->nfinished < GPU_ZPOOL_BATCH_MAX) {
		batch->finished[batch->nfinished++] = item;
	} else {
		gpuReleaseFinished(item);
	}
}

static void
gpuDrainFinished(struct gpu_zpool_batch *batch)
{
	uint32_t n = batch->nfinished;
	batch->nfinished = 0;
	for (uint32_t i = 0; i < n; i++) gpuReleaseFinished(batch->finished[i]);
}

