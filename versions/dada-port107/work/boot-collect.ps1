param([string]$label,[string]$folder,[int]$seconds=100,[string]$mode='--camera-ui',[int]$afterClose=0)
$ErrorActionPreference='Stop'
$fb='E:/Android/Sdk/platform-tools/fastboot.exe'
$adb='E:/Android/Sdk/platform-tools/adb.exe'
$p=New-Item -ItemType Directory -Path "work/$label"
if ((& $adb devices) -match '^DADA_DEVICE_SERIAL\s+device'){
  if ((& $adb -s DADA_DEVICE_SERIAL shell getprop ro.product.device).Trim() -ne 'dada'){throw 'wrong model'}
  & $adb -s DADA_DEVICE_SERIAL reboot bootloader
}
for ($i=0;$i -lt 45;$i++){if ((& $fb devices) -match '^DADA_DEVICE_SERIAL\s'){break}; Start-Sleep -Seconds 1}
try {
python -B -u "$folder/launch_v103_7core.py" $mode
if ($LASTEXITCODE){throw 'cannot launch'}
$sw=[Diagnostics.Stopwatch]::StartNew()
$prev=0
$closedAt=$null
while($sw.Elapsed.TotalSeconds -lt $seconds){
    $t=[int]$sw.Elapsed.TotalSeconds
    if ($mode -eq '--camera-ui' -and $null -eq $closedAt -and $t -ge 100) {break}
    if ($null -ne $closedAt -and $t -lt $prev+30){Start-Sleep -Milliseconds 500;continue}
    if ($mode -eq '--ui-soak' -and $t -lt $prev+30){Start-Sleep -Milliseconds 500;continue}
    if ($t -lt 5 -or ($t -lt 24 -and $t -lt $prev+5) -or ($t -gt 55 -and $t -lt $prev+5) -or $t -eq $prev){Start-Sleep -Milliseconds 120;continue}
    $prev=$t
    if (!((& $fb devices) -match 'xnuloader')){Write-Output "lost at $t"; break}
    $dest=Join-Path $p.FullName ('t{0:d3}.log' -f $t)
    & $fb -s xnuloader oem log 2>$null
    if ($LASTEXITCODE){break}
    & $fb -s xnuloader get_staged $dest 2>$null
    if ($LASTEXITCODE){break}
    Write-Output "$t $((Get-Item $dest).Length)"
    if ($mode -eq '--ui-soak') {
        $sample=Select-String -Path $dest -Pattern 'battmgr: dada battery' | Select-Object -Last 1
        if ($sample -match "temp_c=(\d+).*?soc=(\d+)"){
            if ([int]$Matches[1] -ge 45 -or [int]$Matches[2] -lt 35) {
                & $fb -s xnuloader oem stop
                throw 'stopped on battery limit'
            }
        }
        if (Select-String -Quiet -SimpleMatch 'uibench: done' -Path $dest) {break}
    }
    if ($mode -eq '--camera-ui' -and $null -eq $closedAt -and (Select-String -Quiet -SimpleMatch 'camui: camera stopped=' -Path $dest)) {
        Select-String -SimpleMatch 'camui: camera stopped=' -Path $dest
        if (!(Select-String -Quiet -SimpleMatch 'camui: camera stopped=1' -Path $dest)) {break}
        $closedAt=$t
    }
    if ($null -ne $closedAt -and $t -ge $closedAt+$afterClose) {break}
    if($t%10 -eq 0){rg -a -M 260 'panic\(|cam-selftest: sensor=.*frame=3|gpu-owner:|skipped shader preload|memory-gpu:|hakios: crash' $dest | Select-Object -Last 12}
}
} finally {
    if ($mode -eq '--camera-ui' -and ((& $fb devices) -match '^xnuloader\s')) {
        & $fb -s xnuloader oem stop
        if ($LASTEXITCODE) {throw 'camera test stop failed'}
    }
}
