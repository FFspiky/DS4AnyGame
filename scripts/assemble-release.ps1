param(
    [Parameter(Mandatory=$true)][string]$Stage,
    [switch]$ZipOnly
)
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Split-Path -Parent $PSScriptRoot)).Path
Set-Location -LiteralPath $project
$source = (Resolve-Path -LiteralPath $Stage).Path
$buildRoot = Join-Path $project 'build'
if ((Split-Path -Parent $source) -ne $buildRoot -or (Split-Path -Leaf $source) -notmatch '^release-\d{8}-\d{6}-\d{3}$') {
    throw 'Stage must be the exact release directory under build'
}
$dist = Join-Path $project 'dist'
$backups = Join-Path $project 'runtime\backups'
foreach ($dir in @($dist,$backups)) {
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
}
foreach ($dir in @($dist,$buildRoot,$source,(Join-Path $project 'runtime'),$backups)) {
    $info = Get-Item -LiteralPath $dir -Force
    if (($info.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $info.FullName -ne $dir) { throw "Unexpected link: $dir" }
}
$candidate = Join-Path $source 'DS4AnyGame'
$current = Join-Path $dist 'DS4AnyGame'
foreach ($dir in @($candidate,$current)) {
    if (Test-Path -LiteralPath $dir) {
        $info = Get-Item -LiteralPath $dir
        if (($info.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $info.FullName -ne $dir) { throw "Unexpected package path: $dir" }
    }
}
& '.\.venv\Scripts\python.exe' -X utf8 'scripts\package-release.py' $source
if ($LASTEXITCODE -ne 0) { throw 'Package validation failed' }
$archives = @(Get-ChildItem -LiteralPath $source -File -Filter 'DS4AnyGame-*-win64.zip')
if ($archives.Count -ne 1) { throw 'Expected a single verified archive' }
$archive = $archives[0]
$backup = Join-Path $backups ('previous-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
if (([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($backup))) -ne $backups -or (Test-Path -LiteralPath $backup)) { throw 'Unexpected backup destination' }
New-Item -ItemType Directory -Path $backup | Out-Null
foreach ($file in @($archive.Name,($archive.Name+'.sha256'))) {
    $targetFile = Join-Path $dist $file
    if (Test-Path -LiteralPath $targetFile) {
        Copy-Item -LiteralPath $targetFile -Destination (Join-Path $backup $file)
    }
    Copy-Item -LiteralPath (Join-Path $source $file) -Destination $targetFile
}
if ($ZipOnly) { Write-Output "Portable zip ready in $dist"; return }
if (Get-Process -Name DS4AnyGame -ErrorAction SilentlyContinue | Where-Object { $_.Path -in @("$current\DS4AnyGame.exe","$candidate\DS4AnyGame.exe") -or -not $_.Path }) {
    throw 'Close the installed DS4AnyGame before replacing it. The zip is ready.'
}
# Migrate the local runtime after archive verification. These files never enter the zip.
$previousRuntime = Join-Path $current 'runtime'
if (Test-Path -LiteralPath $previousRuntime) {
    if ((Get-Item -LiteralPath $previousRuntime).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected runtime link' }
    $newRuntime = Join-Path $candidate 'runtime'
    New-Item -ItemType Directory -Path $newRuntime -Force | Out-Null
    foreach ($entry in Get-ChildItem -LiteralPath $previousRuntime -Force) {
        if ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected runtime link' }
        if ($entry.Name -eq 'installers') {
            New-Item -ItemType Directory -Path (Join-Path $newRuntime 'installers') -Force | Out-Null
            foreach ($file in Get-ChildItem -LiteralPath $entry.FullName -File) {
                if (-not ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                    Copy-Item -LiteralPath $file.FullName -Destination (Join-Path $newRuntime 'installers')
                }
            }
        } else {
            Copy-Item -LiteralPath $entry.FullName -Destination $newRuntime -Recurse
        }
    }
}
$previous = Join-Path $backup 'DS4AnyGame'
if ((Split-Path -Parent $previous) -ne $backup -or (Split-Path -Parent $current) -ne $dist -or (Split-Path -Parent $candidate) -ne $source) {
    throw 'Unexpected release directories'
}
if (Test-Path -LiteralPath $current) { Move-Item -LiteralPath $current -Destination $previous }
try {
    Move-Item -LiteralPath $candidate -Destination $current
} catch {
    if ((Test-Path -LiteralPath $previous) -and -not (Test-Path -LiteralPath $current)) {
        Move-Item -LiteralPath $previous -Destination $current
    }
    throw
}
Write-Output "Ready: $current"
Write-Output "Previous package backup: $backup"
