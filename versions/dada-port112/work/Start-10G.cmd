@echo off
pushd "%~dp0"
python -B launch_v103_7core.py --extra-ram-10g %*
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" pause
exit /b %rc%
