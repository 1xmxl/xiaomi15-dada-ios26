set -eu
root=/mnt/ios26-build
w=$root/dada-v80
export TMPDIR=$root/tmp XDG_CACHE_HOME=$root/tmp/turnip-cache PYTHONDONTWRITEBYTECODE=1
z=$HOME/.cache/codex-dada-ios26-20261202
export LD_LIBRARY_PATH=$z/linker/lib PATH=$HOME/.local/bin:$root/ir3-v78/bin:$PATH
mkdir -p $root/turn80
cd $root/turn80
mkdir -p pkgconfig src
if [ ! -f src/.done ]; then
 tar -xzf $root/ir3-v78/mesa-85fda3b.tar.gz --strip-components=1 -C src
 patch -d src -p1 < $root/ir3-v78/mesa-from-85fda3b-full.patch >patch.log
 cmp src/src/freedreno/vulkan/tu_knl_darwin_redwood.h $w/tu_knl_darwin_redwood.h
 for f in $w/ios26-turnip*.tar.gz;do tar -xzf "$f";done
 cp $w/NativeAdrenoABI.h .
 cp $w/IOExtensiblePaniclog.h iPhoneOS26.5.sdk/usr/include/
 touch src/.done
fi
sed "s|/tmp/dada-turnip-20261204.5mbeR6/llvm21/usr/bin/clang-21|/usr/bin/clang-21|g;s|/tmp/dada-turnip-20261204.5mbeR6|$PWD|g" $w/turnip-darwin-clang21.cross >build.cross
sed "s|/tmp/dada-turnip-20261204.5mbeR6|$PWD|g" $w/turnip-zlib.pc > pkgconfig/zlib.pc
(cd iPhoneOS26.5.sdk/usr/lib;for i in libc++ libz libobjc libiconv;do if [ ! -e $i.tbd ];then for j in $i.*.tbd;do if [ -f $j ];then ln -s "$j" "$i.tbd";break;fi;done;fi;done)
(cd iPhoneOS26.5.sdk/System/Library/Frameworks/IOKit.framework;for i in Headers IOKit.tbd;do [ -e $i ] || ln -s Versions/A/$i $i;done;cp $w/IOExtensiblePaniclog.h Headers/)
if [ ! -f build/build.ninja ]; then
 meson setup build src --buildtype=release -Dgallium-drivers= -Dvulkan-drivers=freedreno -Dfreedreno-kmds=darwin -Dtu-darwin-abi-dir=$PWD -Dplatforms=macos -Dglx=disabled -Degl=disabled -Dgbm=disabled -Dopengl=false -Dllvm=disabled -Dshared-glapi=disabled -Dxmlconfig=disabled -Dshader-cache=enabled -Dtools= -Dbuild-tests=false -Dvideo-codecs= -Dvulkan-layers= -Dlibunwind=disabled -Dvalgrind=disabled -Dexpat=disabled -Dzstd=disabled --wrap-mode=nodownload --cross-file=build.cross
fi
cd build
ninja -t targets all | grep 'tu_knl_darwin.cc.o:' | head
o=$(ninja -t targets all|awk -F: '/tu_knl_darwin.cc.o:/{print $1;exit}')
test -n "$o"
ninja -j3 "$o"
cp "$o" $w/transport-before.o
cp $w/transport80-candidate.h ../src/src/freedreno/vulkan/tu_knl_darwin_redwood.h
ninja -j3 "$o"
cp "$o" $w/transport-after.o
cp $w/tu_knl_darwin_redwood.h ../src/src/freedreno/vulkan/tu_knl_darwin_redwood.h
sha256sum $w/transport-*.o