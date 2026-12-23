param(
    [switch]$StageOnly
)
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Split-Path -Parent $PSScriptRoot)).Path
Set-Location -LiteralPath $project
$python = Join-Path $project '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Set up the Python environment first' }
if (-not (Test-Path -LiteralPath 'node_modules\.bin\esbuild.cmd' -PathType Leaf)) {
    & npm.cmd ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw 'Node dependency installation failed' }
}
& npm.cmd run build
if ($LASTEXITCODE -ne 0) { throw 'UI build failed' }
& $python -X utf8 'scripts/build-bridge.py'
if ($LASTEXITCODE -ne 0) { throw 'Native bridge build or self-test failed' }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$stage = Join-Path $project "build\release-$stamp"
New-Item -ItemType Directory -Path $stage | Out-Null
$work = Join-Path $project "build\pyinstaller-$stamp"
$oldPath = $env:PATH
try {
    # Do not resolve DLLs from unrelated graphics, CUDA or development suites.
    $env:PATH = "$project\.venv\Scripts;$env:SystemRoot\System32;$env:SystemRoot"
    & $python -m PyInstaller --log-level WARN --distpath $stage --workpath $work 'DS4AnyGame.spec'
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
} finally {
    $env:PATH = $oldPath
}
$stage | Set-Content -LiteralPath 'build\latest-stage.txt' -Encoding utf8
if ($StageOnly) { Write-Output "Staged $stage"; return }
& (Join-Path $PSScriptRoot 'assemble-release.ps1') -Stage $stage
