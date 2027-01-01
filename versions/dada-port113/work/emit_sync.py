"""Extract the actual callback and post-submit paths for a host-only test."""
from pathlib import Path
from emit_tests import section, work
import shutil, sys

def emit(src):
    out=work/'sync-tests'
    out.mkdir(exist_ok=True)
    fb=(src/'MiniIOMobileFramebuffer.cpp').read_text(encoding='utf8')
    gpu=(src/'RedwoodGPU.cpp').read_text(encoding='utf8')
    assert fb.count('(thread_call_param_t)(uintptr_t)fVSyncTime, fVSyncTime')==4
    assert 'gDadaFrameInfo, "fbfi", 0' in fb
    code=section(fb,'void\nIOMobileFramebufferUserClient::vsyncFired(', 'static bool\ntraceTouch(')
    code+=section(fb,'void\nIOMobileFramebufferUserClient::vsync(', 'IOReturn\nIOMobileFramebufferUserClient::externalMethod(')
    (out/'callback.inc').write_text(code,encoding='utf8',newline='\n')
    ref=section(fb,'\tcase kFBMethodSupportedFrameInfo:','\n\tcase ')
    (out/'info.inc').write_text(ref,encoding='utf8',newline='\n')
    code=section(gpu,'\t__atomic_store_n(&gpuPublishing, true, __ATOMIC_SEQ_CST);\n\tdada_gpu_next_ring(fYields ? 1 : 0);', '\tif (fProbe && request->fence != 0) {')
    code+=section(gpu,'\tfor (uint32_t i = 0; request->fence != 0 && i < request->nr_bos; i++) {','\tstruct gpu_zpool_batch zbatch;')
    (out/'retry.inc').write_text(code,encoding='utf8',newline='\n')
    shutil.copyfile(work/'test_sync.cpp',out/'test_sync.cpp')

if __name__=='__main__':emit(Path(sys.argv[1]))
