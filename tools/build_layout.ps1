[CmdletBinding()]
param(
    [ValidateSet('Compare','Custom')][string]$Mode = 'Compare',
    [string]$Variant = (Join-Path $PSScriptRoot '../firmware/custom'),
    [string]$Review,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
if ($Mode -eq 'Custom' -and !$Review) { throw 'Pass -Review with the ID of the inspected Compare report.' }
$build = Join-Path $PSScriptRoot 'pr03_layout.py'
$arguments = @('--mode', $Mode.ToLowerInvariant(), '--variant', (Resolve-Path -LiteralPath $Variant).Path)
if ($Review) { $arguments += @('--review', $Review) }
if ($CheckOnly) { $arguments += '--check-only' }
uv run --quiet --no-project --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -I -B $build @arguments
if ($LASTEXITCODE -ne 0) { throw "PR03 layout $Mode failed. See the local run report." }
