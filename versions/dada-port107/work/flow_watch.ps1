param([string]$label=('flow-'+(Get-Date -Format 'yyyyMMdd-HHmmss')),[string]$folder='outputs/V105m')
$ErrorActionPreference='Stop'
$fb='E:/Android/Sdk/platform-tools/fastboot.exe'
$adb='E:/Android/Sdk/platform-tools/adb.exe'
$p=Join-Path (Resolve-Path work).Path $label
if ((& $adb devices) -match '^DADA_DEVICE_SERIAL\s+device'){
  if ((& $adb -s DADA_DEVICE_SERIAL shell getprop ro.product.device).Trim() -ne 'dada'){throw 'wrong model'}
  & $adb -s DADA_DEVICE_SERIAL reboot bootloader
}
for ($i=0;$i -lt 45;$i++){if ((& $fb devices) -match '^DADA_DEVICE_SERIAL\s'){break}; Start-Sleep -Seconds 1}
python -B -u "$folder/launch_v103_7core.py" --ui-flow --logs --log-dir $p
if($LASTEXITCODE){throw 'UI flow incomplete'}
