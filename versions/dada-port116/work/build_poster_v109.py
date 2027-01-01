"""Compile, sign and check the 23G90 PosterBoard compatibility library."""
import struct
from pathlib import Path
from build_vm import build
from gpu106 import inspect,commands,digest

WORK=Path(__file__).resolve().parent
NAME='libredwood26_poster.dylib'
ID='/redwood/lib/'+NAME
def verify(data):
    deps,exports,_=inspect(data, require_exports=False)
    assert not exports and deps=={b'/usr/lib/libSystem.B.dylib',b'/usr/lib/libobjc.A.dylib',
            b'/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation'},(deps,exports)
    ids=[];targets=[]
    for kind,pos,sz in commands(data):
        if kind==13:
            off=pos+struct.unpack_from('<I',data,pos+8)[0]
            ids.append(data[off:pos+sz].split(b'\0')[0].decode())
        if kind==50: targets.append(struct.unpack_from('<II',data,pos+8))
    assert ids==[ID] and targets==[(2,17<<16)],(ids,targets)
    for key in (b'@24@0:8I16B20',b'D113 P p=',b'cputop=15',b'finalizeSnapshotBundle:',b'LSApplicationExtensionRecord', b'initWithBundleIdentifier:error:',b'URL\0',
                b'fetchGalleryLayoutWithCompletion:', b'V109 basic mask=', b'RW_V29_POSTER_FIX',
                b'RW_POSTER_VERBOSE', b'RW_POSTER_FACE_FORCE_PROBE', b'v24@0:8@?16',b'.rw_v30_safe_gallery'):
        assert key in data,key
    print('PASS Poster arm64e iOS17 code pages / ID / 3 deps / 0 exports',len(data),digest(data))

def main():
    cmd=f"""clang-21 --ld-path=/home/BUILD_USER/.cache/codex-dada-ios26-20261202/linker/bin/arm64-apple-darwin20.0.0-ld \
-target arm64e-apple-ios17.0 -isysroot /home/BUILD_USER/dada/local-dependencies/iPhoneOS16.5.sdk \
-Os -fblocks -dynamiclib -Wall -Wextra -Wformat=2 -Werror -install_name {ID} \
-Wl,-adhoc_codesign -o {NAME} inject_poster26.c -framework CoreFoundation -lobjc"""
    inputs=[WORK/n for n in ('inject_poster26.c','gate112.h','poster113.inc','poster113.h')]
    both=build(inputs,cmd+'\ncp '+NAME+' one\n'+cmd,[NAME,'one'])
    data=both[NAME]
    assert data==both['one']
    print('PASS poster double build')
    verify(data)
    for name in (NAME,'po.dylib'): (WORK/name).write_bytes(data)

if __name__=='__main__': main()
