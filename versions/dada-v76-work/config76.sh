set -eu
mkdir -p bin
ln -sf "$HOME/.cache/codex-dada-ios26-20261202/glslang-validator-14.3.0" bin/glslangValidator
export PATH="$PWD/bin:$HOME/.local/bin:$PATH"
export CC=clang CXX=clang++
meson setup build mesa --wrap-mode=nofallback --buildtype=plain -Dc_args='-O1 -g0' -Dcpp_args='-O1 -g0' -Db_ndebug=true -Dplatforms=[] -Dgallium-drivers=[] -Dvulkan-drivers=freedreno -Dfreedreno-kmds=kgsl -Dllvm=disabled -Dglx=disabled -Degl=disabled -Dgbm=disabled -Dopengl=false -Dgles1=disabled -Dgles2=disabled -Dshared-glapi=disabled -Dvideo-codecs=[] -Dvalgrind=disabled -Dlibunwind=disabled -Dzstd=disabled -Dspirv-tools=disabled -Dbuild-tests=false -Dglvnd=disabled -Dvulkan-beta=true