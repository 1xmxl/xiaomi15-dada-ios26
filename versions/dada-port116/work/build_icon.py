"""Compile the SpringBoard dylib on the configured build VM."""
from pathlib import Path
import hashlib
from gpu106 import inspect
from build_vm import build

work = Path(__file__).resolve().parent
name = 'libdada-icon-flat.dylib'
files = ['dada_icon_flat.m', 'home_pages.h', 'clock_hook.h', 'ui_flow.h','cb_barrier116.h','cb_barrier116.inc']
cmd = ('clang-21 '
        '--ld-path=/home/BUILD_USER/.cache/codex-dada-ios26-20261202/linker/bin/arm64-apple-darwin20.0.0-ld '
        '-target arm64e-apple-ios16.5 -isysroot /home/BUILD_USER/dada/local-dependencies/iPhoneOS16.5.sdk '
        '-fblocks -fobjc-arc -O2 -Wall -Werror -dynamiclib '
        f'-install_name /redwood/lib/{name} -Wl,-adhoc_codesign -o {name} dada_icon_flat.m '
        '-framework Foundation -framework CoreFoundation -framework CoreGraphics -framework QuartzCore -framework UIKit')
# Compile in separate ephemeral sessions, preserving the output filename.
dest=work.parent/'icon116'
dest.mkdir(exist_ok=True)
control=work.parents[1]/'V115'/name
old=control.read_bytes()
assert hashlib.sha256(old).hexdigest()=='50d88a7bac170a0e880e932244d2d42d04179af458fccc47ee4d1ed04b55fca4'
deps0,exports0,_=inspect(old,require_exports=False)
assert len(deps0)==7 and not exports0
for i in (1,2):
    data=build([work / f for f in files],cmd,[name])[name]
    deps,exports,_=inspect(data,require_exports=False)
    assert data!=old and deps==deps0 and not exports
    assert all(k in data for k in (b'RW_SPOTLIGHT_ICON_FIX',b'flow104c',b'page104b installed',
        b'calendarIconImageProviderHasChanged:',name.encode(),b'RW_CB_BARRIER_FIX',b'_sendBarrier',b'D116 CB p='))
    (dest/f'pass{i}.dylib').write_bytes(data)
    print('PASS icon arm64e signed build',i,len(data),hashlib.sha256(data).hexdigest())
assert (dest/'pass1.dylib').read_bytes()==data
(work/name).write_bytes(data)
print('PASS icon x2 identical, 7 unchanged dependencies, no exports')
