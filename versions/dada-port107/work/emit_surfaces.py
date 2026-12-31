"""Compile the same surface methods used by the kernel against fake XNU objects."""
from pathlib import Path
from emit_tests import work, section
import shutil, sys

def emit(src):
    out=work/'surface-tests'
    out.mkdir(exist_ok=True)
    s=(src/'RedwoodGPU.cpp').read_text(encoding='utf8')
    types=section(s,'struct redwood_surface {','struct redwood_show {')+section(s,'#define GPU_SURFACE_BUCKETS','/*\n * A buffer of the program')
    types+=section(s,'struct gpu_left {','/*\n * A buffer of the program') if 'struct gpu_left {' not in types else ''
    defs='\n'.join(line for line in s.splitlines() if line.startswith(('#define GPU_BUFFERS ', '#define GPU_SURFACE_MAX ', '#define kRedwoodDescribe ')))
    (out/'types.inc').write_text(defs+'\n'+types,encoding='utf8')
    (out/'finished.inc').write_text(section(s,'#define GPU_ZPOOL_BATCH_MAX','static IOLock * gZeroPoolLock;'))
    wait=section(s,'static inline uint32_t\nredwood_dedup_fences(', '/*\n * With two rings: every one of')
    wait+=section(s,'static bool gpuPublishing;', '/*\n * Boot-arg touch_lat=1:')
    (out/'wait.inc').write_text(wait,encoding='utf8',newline='\n')
    (out/'trim.inc').write_text(section(s,'void\nRedwoodGPUUserClient::dropKeptDeferred(', '/* With the lock held, the GPU done')+
        section(s,'void\nRedwoodGPUUserClient::trimIdle(', 'extern "C" void dada_gpu_trim_idle'))
    functions=section(s,'void\nRedwoodGPUUserClient::freeBuffer(','IOReturn\nRedwoodGPUUserClient::clientClose(')
    functions+=section(s,'struct gpu_buffer *\nRedwoodGPUUserClient::newBuffer(','/* With the lock held. */')
    functions+=section(s,'/* All index access is under gGPULock.', 'IOReturn\nRedwoodGPUUserClient::gemInfo(')
    assert (work/'gpu_surfaces.inc').read_text(encoding='utf8').strip() in functions
    (out/'methods.inc').write_text(functions,encoding='utf8')
    refresh=section(s,'\t\tif (b->surface != NULL) {\n\t\t\tMiniIOSurface * s = b->surface;\n\t\t\tuint32_t seed = s->shared()->seed;', ' else if (b->flags & GPU_BUFFER_HOST)')
    (out/'submit.inc').write_text(refresh+'\n',encoding='utf8')
    shutil.copyfile(work/'test_surfaces.cpp',out/'test_surfaces.cpp')

if __name__=='__main__':emit(Path(sys.argv[1]))

