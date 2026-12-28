@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "UV_CACHE_DIR=%CD%\.cache\uv"
set "UV_PYTHON_INSTALL_DIR=%CD%\.cache\python"
set "UV_DIR=.cache\bootstrap\0.11.21"
set "UV_ZIP=%UV_DIR%\uv.zip"
set "UV_SHA=ace861f360c6de2babedc1607d0f454b6b09a820dbc8182dc15af927e4df9589"
if not exist "%UV_DIR%" mkdir "%UV_DIR%" || goto failed
echo Checking the Windows build tools...
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; if (-not [Environment]::Is64BitOperatingSystem) {throw '64-bit Windows required'}; if (!(Test-Path -LiteralPath $env:UV_ZIP) -or [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($env:UV_ZIP))).Replace('-','') -ne $env:UV_SHA) { & curl.exe -fsSL --retry 3 https://github.com/astral-sh/uv/releases/download/0.11.21/uv-x86_64-pc-windows-msvc.zip -o $env:UV_ZIP; if ($LASTEXITCODE -ne 0 -or [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($env:UV_ZIP))).Replace('-','') -ne $env:UV_SHA) {throw 'uv download or checksum failed'} }"
if errorlevel 1 goto failed
tar.exe -xf "%UV_ZIP%" -C "%UV_DIR%" uv.exe
if errorlevel 1 goto failed
"%UV_DIR%\uv.exe" run --frozen --managed-python --python 3.12.13 python -u tools\build.py %*
if errorlevel 1 goto failed
popd
if not defined CI pause
exit /b 0

:failed
echo Build stopped. See the message above and the troubleshooting section in README.md.
popd
if not defined CI pause
exit /b 1
