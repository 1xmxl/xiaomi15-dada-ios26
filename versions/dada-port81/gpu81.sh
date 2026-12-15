#!/bin/bash
set -eu
root=/mnt/ios26-build
export TMPDIR=$root/tmp XDG_CACHE_HOME=$PWD/cache PYTHONDONTWRITEBYTECODE=1
z=$HOME/.cache/codex-dada-ios26-20261202
export LD_LIBRARY_PATH=$z/linker/lib PATH=$HOME/.local/bin:$root/ir3-v78/bin:$PATH
w=$PWD
mkdir -p gpu81
cd gpu81
if [ ! -e build ];then cp -a "$root/turn80/build" .; fi
if [ ! -e src ];then
 for i in NativeAdrenoABI.h iPhoneOS26.5.sdk; do ln -s "$root/turn80/$i" .; done
 python3 -B - <<'PY'
from pathlib import Path
import shutil, re
s=Path('/mnt/ios26-build/turn80/src')
targets=set()
for p in Path('..').glob('g2*.patch'):
 targets.update(re.findall(r'^\+\+\+ b/(\S+)',p.read_text(),re.M))
def clone(d):
 r=d.relative_to(s)
 out=Path('src')/r;out.mkdir()
 for f in d.iterdir():
  name=str(f.relative_to(s))
  if name in targets:shutil.copy2(f,out/f.name)
  elif any(i.startswith(name+'/') for i in targets):clone(f)
  else:(out/f.name).symlink_to(f)
clone(s)
PY
 patch --batch --forward --fuzz=0 -d src -p1 -i "$w/gpu81-applied.patch"
fi
cd build
ninja -j3 src/freedreno/vulkan/libvulkan_freedreno.dylib
python3 -B "$root/dada-v80/relink-turnip.py"
cp ../libvulkan_freedreno.dylib "$w/turnip81.dylib"
sha256sum "$w/turnip81.dylib"
