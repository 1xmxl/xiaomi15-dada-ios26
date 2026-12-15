$ErrorActionPreference='Stop'
. ./env-rust.ps1
$env:PATH="C:/Program Files/Microsoft Visual Studio/2022/Community/Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin;C:/Program Files/Microsoft Visual Studio/2022/Community/Common7/IDE/CommonExtensions/Microsoft/CMake/Ninja;$mingw;$env:PATH"
$env:HOME=$work
$env:LOCALAPPDATA="$work/tmp"
$env:APPDATA="$work/tmp"
$env:CC="$mingw/clang.exe"
$env:CXX="$mingw/clang++.exe"
$rev=(Get-Content rev76 -Raw | ConvertFrom-Json).sha
if (!(Test-Path spvnew/DEPS)){
curl.exe -fsSL --retry 2 --max-time 550 "https://codeload.github.com/KhronosGroup/SPIRV-Tools/tar.gz/$rev" -o tools76long.tgz
if ($LASTEXITCODE) {throw 'tools'}
New-Item -ItemType Directory -Force spvnew | Out-Null
tar.exe -xzf tools76long.tgz -C spvnew --strip-components 1
}
$header=[regex]::Match((Get-Content spvnew/DEPS -Raw),"'spirv_headers_revision':\s*'([a-z0-9]+)'").Groups[1].Value
if ($header.Length -ne 40){throw 'headers revision'}
Write-Host $rev $header
if (!(Test-Path spvnew/external/spirv-headers/CMakeLists.txt)){
curl.exe -fsSL --retry 2 --max-time 550 "https://codeload.github.com/KhronosGroup/SPIRV-Headers/tar.gz/$header" -o headers76long.tgz
if ($LASTEXITCODE) {throw 'headers'}
New-Item -ItemType Directory -Force spvnew/external/spirv-headers | Out-Null
tar.exe -xzf headers76long.tgz -C spvnew/external/spirv-headers --strip-components 1
}
cmake.exe -G Ninja -S spvnew -B valbuild -DCMAKE_BUILD_TYPE=Release -DSPIRV_SKIP_TESTS=ON -DSPIRV_WERROR=OFF -DSPIRV_TOOLS_BUILD_STATIC=ON -DSPIRV_TOOLS_BUILD_SHARED=OFF -DCMAKE_EXPORT_NO_PACKAGE_REGISTRY=ON
if($LASTEXITCODE){throw 'cfg'}
cmake.exe --build valbuild --target spirv-val -j 6
if($LASTEXITCODE){throw 'val'}
& valbuild/tools/spirv-val.exe --version