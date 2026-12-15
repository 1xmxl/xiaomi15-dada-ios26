. ./env-rust.ps1
$env:METAL2VULKAN_SPIRV_VAL="F:/dada-v76-work/valbuild/tools/spirv-val.exe"
$env:PATH="F:/dada-v76-work/valbuild/tools;$env:PATH"
$env:HOME=$work
$env:LOCALAPPDATA="$work/tmp"
$env:APPDATA="$work/tmp"
$env:CARGO_PROFILE_TEST_DEBUG=0
$env:CARGO_BUILD_JOBS='4'
$env:RUSTC_WRAPPER=''
$env:CARGO_TERM_COLOR='never'
$env:RUST_TEST_THREADS='4'

$ErrorActionPreference='Stop'
python.exe -B compare_table77.py
if($LASTEXITCODE){throw 'sources'}
foreach($key in 'observed76','observed77'){
 $env:CARGO_TARGET_DIR=if($key -eq "observed76"){"$work/tmp/tables-build"}else{"$work/tmp/tables-77-build"}
 cargo.exe test --offline --locked --manifest-path "tmp/$key/Cargo.toml" -p metal2vulkan --lib -- compare_actual_outputs_offline --nocapture *> "$key.log"
 if($LASTEXITCODE -or !(Test-Path "$key.tsv")){ throw $key }
 $version=if($key -eq "observed76"){"2303"}else{"2305"}
 if((Get-Content "$key.tsv" -TotalCount 7)[6] -ne "semantics`t$version"){throw "unexpected cache version for $key"}
 Get-Content "$key.log" -Tail 5
}
