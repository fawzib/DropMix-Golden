# Offline build of the factory PR03 image. No device access.
param(
    [string]$XapRoot = $env:PR03_XAP_ROOT,
    [string]$ReferenceImage,
    [string]$FactoryProfile = (Join-Path $env:LOCALAPPDATA 'DropMix-Golden\stock-rebuild\matching-c\PR03-source-build\PR03-factory.dpapi'),
    [string]$OutputFile,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$previousPath = $env:PATH
try {
    if (-not $XapRoot) {
        $config = Join-Path $env:LOCALAPPDATA 'DropMix-Golden\stock-rebuild\matching-c\XAP-root.txt'
        if (-not (Test-Path -LiteralPath $config -PathType Leaf)) {
            throw 'Provide the local XAP-build directory with -XapRoot or PR03_XAP_ROOT.'
        }
        $XapRoot = (Get-Content -Raw -LiteralPath $config).Trim()
    }
    $env:PATH = (Join-Path $XapRoot 'msys\usr\bin') + ';' + $previousPath
    $compiler = Join-Path $XapRoot 'msys\work\install\gcc\bin\xap-local-xap-gcc.exe'
    $bins = Join-Path $XapRoot 'msys\work\install\binutils\bin'
    $sdk = Join-Path $XapRoot 'ref-abi'
    $check = Join-Path $PSScriptRoot 'pr03_match.py'
    $paths = @('--compiler', $compiler, '--binutils', $bins, '--reference', $sdk, '--profile', $FactoryProfile)
    if ($ReferenceImage) { $paths += @('--image', $ReferenceImage) }
    if ($CheckOnly -and $OutputFile) { throw 'Specify either -CheckOnly or -OutputFile.' }
    if (-not $CheckOnly) {
        if (-not $OutputFile) {
            $folder = Join-Path $env:LOCALAPPDATA 'DropMix-Golden\stock-rebuild\matching-c'
            $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
            $new = New-Item -ItemType Directory -Path (Join-Path $folder "rebuild-$stamp")
            $OutputFile = Join-Path $new.FullName 'C3410_CSR_PR03_update.img'
        }
        if (Test-Path -LiteralPath $OutputFile) { throw 'Choose a new file. No overwrites are permitted.' }
        $paths += @('--output', $OutputFile)
    }
    uv run --offline --with pycparser==3.0 python -B $check @paths
    if ($LASTEXITCODE -ne 0) { throw 'PR03 build or comparison failed.' }
} finally {
    $env:PATH = $previousPath
}
