"""Compile the SpringBoard dylib on the configured build VM."""
from pathlib import Path
import tempfile
from build_vm import build

work = Path(__file__).resolve().parent
name = 'libdada-icon-flat.dylib'
files = ['dada_icon_flat.m', 'home_pages.h', 'clock_hook.h', 'ui_flow.h']
data = build([work / f for f in files], 'clang-21 '
        '--ld-path=/home/BUILD_USER/.cache/codex-dada-ios26-20261202/linker/bin/arm64-apple-darwin20.0.0-ld '
        '-target arm64e-apple-ios16.5 -isysroot /home/BUILD_USER/dada/local-dependencies/iPhoneOS16.5.sdk '
        '-fblocks -fobjc-arc -O2 -Wall -Werror -dynamiclib '
        f'-install_name /redwood/lib/{name} -Wl,-adhoc_codesign -o {name} dada_icon_flat.m '
        '-framework Foundation -framework CoreFoundation -framework CoreGraphics -framework QuartzCore -framework UIKit', [name])[name]
with tempfile.TemporaryDirectory(dir=work) as td:
    target = Path(td) / name
    target.write_bytes(data)
    if not data.startswith(bytes.fromhex('cffaedfe0c00000102')) or not all(
            token in data for token in (bytes.fromhex('fade0cc0'), b'RW_SPOTLIGHT_ICON_FIX', b'flow104c', b'page104b installed', b'calendarIconImageProviderHasChanged:', name.encode())):
        raise ValueError('unexpected dylib')
    target.replace(work / name)
    print(name, len(data))
