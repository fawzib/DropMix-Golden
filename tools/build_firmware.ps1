# Only the stock control is kept in the repository. Never deploy a build here.
[CmdletBinding()]
param(
    [ValidateSet('Stock','Compare','Custom')][string]$Mode = 'Stock',
    [string]$Variant,
    [string]$XapRoot = (Join-Path $env:LOCALAPPDATA 'DropMix-Golden\stock-rebuild\PR03-toolchain'),
    [string]$FactoryProfile = (Join-Path $env:LOCALAPPDATA 'DropMix-Golden\stock-rebuild\matching-c\PR03-source-build\PR03-factory.dpapi'),
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
if (($Mode -eq 'Stock') -eq [bool]$Variant) {
    throw 'Use -Variant only with Compare or Custom. Both require it.'
}
$build = Join-Path $PSScriptRoot 'pr03_pipeline.py'
$arguments = @('--mode', $Mode.ToLowerInvariant(), '--toolchain', $XapRoot, '--profile', $FactoryProfile)
if ($Variant) { $arguments += @('--variant', (Resolve-Path -LiteralPath $Variant).Path) }
if ($CheckOnly) { $arguments += '--check-only' }
uv run --quiet --no-project --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -I -B $build @arguments
if ($LASTEXITCODE -ne 0) { throw "PR03 $Mode validation failed. See the local run report." }
