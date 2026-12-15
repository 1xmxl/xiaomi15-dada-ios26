#include "PrimeShaders.h"
// NX789J primer ABI and AdrenoMetal library inventory, scoped to the worker.
extern "C" __attribute__((used,visibility("default")))
int redwood_metal_prime_worker_run(id device, unsigned delay, const char *cache, const char *list) {
    const char *worker = getenv("NATIVE_METAL_PRIMER_WORKER");
    if (!worker || strcmp(worker,"1") || !device) return 1;
    const std::string root = cache && *cache ? cache : "/private/var/mobile/Library/Caches/com.redwood.m2v-shared/m2v";
    if (root != redwood::gCacheDirectory || access(root.c_str(), W_OK)) return 2;
    prime::run((id<MTLDevice>)device,root,delay,list ? list : "",true);
    native_bridge_metal_quiet_problems(false);
    return native_prime_libraries_done && !native_prime_libraries_failed ? 0 : 3;
}
