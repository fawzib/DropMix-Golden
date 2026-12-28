@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
echo DropMix Golden - Offline Windows build
set "RUNTIME=.cache\java-win"
set "BUNDLE=vendor\java-win-x64.tar.gz"
set "EXPECTED=706a4f0e97ef2935db9176a4c24bd774d28a94906ba94577d912560fb8eccecf"
if not exist "%RUNTIME%" mkdir "%RUNTIME%" || goto failed
powershell.exe -NoProfile -NonInteractive -Command "if ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($env:BUNDLE))).Replace('-','') -ne $env:EXPECTED) { Write-Error 'Damaged or missing Windows tool archive'; exit 1 }"
if errorlevel 1 goto failed
tar.exe -xzf "%BUNDLE%" -C "%RUNTIME%"
if errorlevel 1 goto failed
"%RUNTIME%\bin\java.exe" -Xmx1024m -Dfile.encoding=UTF-8 builder\Builder.java %*
if errorlevel 1 goto failed
popd
if not defined CI pause
exit /b 0

:failed
echo Build stopped. See README.md for troubleshooting.
popd
if not defined CI pause
exit /b 1
