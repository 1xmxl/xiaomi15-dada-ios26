set -eu
root=/mnt/ios26-build
w=$root/dada-v80
export TMPDIR=$root/tmp XDG_CACHE_HOME=$root/tmp/turnip-cache PYTHONDONTWRITEBYTECODE=1
z=$HOME/.cache/codex-dada-ios26-20261202
export LD_LIBRARY_PATH=$z/linker/lib PATH=$HOME/.local/bin:$root/ir3-v78/bin:$PATH
cd $root/turn80/build
file=../src/src/freedreno/vulkan/tu_knl_darwin_redwood.h
trap 'cp "$w/tu_knl_darwin_redwood.h" "$file"' EXIT
for phase in before after;do
 if [ "$phase" = before ];then cp $w/tu_knl_darwin_redwood.h $file;else cp $w/transport80-candidate.h $file;fi
 ninja -j3 src/freedreno/vulkan/libvulkan_freedreno.dylib
 python3 -B $w/relink-turnip.py
 cp ../libvulkan_freedreno.dylib $w/turnip-$phase.dylib
 sha256sum $w/turnip-$phase.dylib
done