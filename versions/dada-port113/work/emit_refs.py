from pathlib import Path
from emit_tests import work,section
import shutil,sys

def emit(src):
    out=work/'refs-tests'
    out.mkdir(exist_ok=True)
    s=(src/'MiniIOSurface.cpp').read_text(encoding='utf8')
    defs=section(s,'struct minisurf_client_ref {','class IOSurfaceRootUserClient :')
    defs+=section(s,'struct minisurf_notifier {','static struct minisurf_notifier * gNotifiers;')
    (out/'refs.inc').write_text(defs,encoding='utf8',newline='\n')
    code=section(s,'static bool\nsurfaceDetachLast(', '/* Forward declarations for K90 zero-use')
    code+=section(s,'static void\nchangeSurfaceUse(MiniIOSurface * surface, uint32_t category, int delta)\n{', 'static void\ndeliverZeroUsesLocked(void)\n{')
    code+=section(s,'void\nIOSurfaceRootUserClient::closeSurfaceRefs(', 'IOReturn\nIOSurfaceRootUserClient::clientClose(')
    code+=section(s,'struct minisurf_client_ref *\nIOSurfaceRootUserClient::findRef(', 'static uint32_t\nresultSize(')
    code+=section(s,'IOReturn\nIOSurfaceRootUserClient::methodLookup(', 'IOReturn\nIOSurfaceRootUserClient::methodLookupFromPort(')
    assert (work/'surface_refs.inc').read_text(encoding='utf8').strip() in code
    assert 'addRef(' not in s
    (out/'methods.inc').write_text(code,encoding='utf8',newline='\n')
    shutil.copyfile(work/'test_refs.cpp',out/'test_refs.cpp')

if __name__=='__main__':emit(Path(sys.argv[1]))
