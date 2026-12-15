from pathlib import Path
import difflib
v=Path('F:/dada-v76-work')
old=(v/'NativeBridgeMetalFrontend.mm').read_text()
base=Path('F:/dada-v67-work/gpu-bridge/NativeBridgeMetalFrontend.mm').read_text()
def block(src,start,end):
 i=src.index(start);return src[i:src.index(end,i)]
tail='// The runtime\'s half of a commit'
sync=block(base,' if(nativeIsRenderServer() && self.nativePresentation) {',tail)
assert sync in Path('F:/dada-port81/NativeBridgeMetalFrontend.mm').read_text()
new=old.replace(block(old,' // v68: Under 3-slot',tail),sync)
f=block(base,'#if (defined(__IPHONE_OS_VERSION_MIN_REQUIRED) && __IPHONE_OS_VERSION_MIN_REQUIRED >= 270000)', '\n}\n')
assert 'flushSurfaces' in f
new=new.replace(block(new,'// v68: RedwoodGPU maps','\n}\n'),f)
assert new.count('static uint64_t flushSurfaces')==1 and 'gSyncPresentCommit' not in new
Path('NativeBridgeMetalFrontend.mm').write_bytes(new.encode())
Path('v76-to-v84.diff').write_bytes(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),'a/NativeBridgeMetalFrontend.mm','b/NativeBridgeMetalFrontend.mm')).encode())
Path('link84.ps1').write_text((v/'link.ps1').read_text().replace('/mnt/ios26-build/v76-metal','/mnt/ios26-build/dada-port84/metal').replace('set -eu; cd','set -eu; export TMPDIR=/mnt/ios26-build/tmp; cd').replace('REDWOOD_METAL_V76','REDWOOD_METAL_V84'))
