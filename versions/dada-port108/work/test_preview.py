"""Run on Linux with gcc, against the generated media_video_caps.inc shipped here."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

root=Path(__file__).resolve().parent
stage=root/'staged'
if not stage.exists():stage=root.parent/'staged-camera'
src=(stage/'media_video_caps.inc').read_text(encoding='utf8')
start=src.index('CVImageBufferRef preview = CMSampleBufferGetImageBuffer(sample);')
end=src.index('if (preview && (n <= 3',start)
c=r'''
#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#include <stdio.h>
typedef void *IOSurfaceRef, *CVImageBufferRef;
static unsigned locks, unlocks, seed, fmt;
static int fail;
static IOSurfaceRef backing_store;
#define CMSampleBufferGetImageBuffer(s) (s)
#define CVPixelBufferGetIOSurface(s) (backing_store)
#define CVPixelBufferGetPixelFormatType(s) (fmt)
int IOSurfaceLock(IOSurfaceRef p, uint32_t options, uint32_t *out) {
    assert(p && !options && !out); locks++;
    return fail;
}
int IOSurfaceUnlock(IOSurfaceRef p, uint32_t options, uint32_t *out) {
    assert(p && !options && !out && !fail); unlocks++; seed+=2;
    return 0;
}
void publish(void *sample, bool skip) {
''' + src[start:end] + r'''
}
int main(void) {
    unsigned dummy=0;
    fmt='420f'; seed=3;
    publish(&dummy,false);
    backing_store=&dummy;
    publish(NULL,false); publish(&dummy,true);
    fmt='BGRA'; publish(&dummy,false);
    assert(!locks && !unlocks);
    fmt='420f';
    for(unsigned i=0;i<900;i++) {
        publish(&dummy,false);
        assert(seed==5+2*i);
    }
    fail=1; publish(&dummy,false);
    assert(locks==901 && unlocks==900);
    puts("preview publication OK");
}
'''
with TemporaryDirectory() as tmp:
    p=Path(tmp)/'preview.c'
    p.write_text(c,encoding='utf8')
    exe=p.with_suffix('')
    subprocess.run(['gcc','-Werror','-Wno-multichar','-fsanitize=address,undefined',str(p),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
