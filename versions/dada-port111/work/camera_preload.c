/* Loaded by cameracaptured only. Defer shader compilation to actual camera use.
 * The system framework and its normal Metal device stay available. */
#include <unistd.h>
extern int FigCapturePreloadShaders(void);
static int skip_camera_warmup(void)
{
    static const char msg[] = "dada: cameracaptured skipped shader preload\n";
    (void)write(STDERR_FILENO, msg, sizeof(msg) - 1);
    return 0;
}
__attribute__((used, section("__DATA,__interpose")))
static const struct { const void *replacement, *original; } preload = {
    (const void *)(unsigned long)&skip_camera_warmup,
    (const void *)(unsigned long)&FigCapturePreloadShaders
};
