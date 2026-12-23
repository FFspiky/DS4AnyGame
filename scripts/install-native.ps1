# Verify the optional installer only. Download and installation are independent.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$installer = Join-Path $root 'runtime\installers\vDSSetup-0.4.0-rc1-x64.exe'
$expected = 'df7b8fa7c9116485ebac9e527dc5dd20e0cf5e8139dfd275f316645fa7534f65'
if ((Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -ne $expected) {
    throw 'Unexpected vDS package. Get x64 from https://github.com/hurryman2212/vds/releases/tag/0.4.0-rc1'
}
Write-Output "Verified $installer"
Write-Output 'Start the verified installer separately. The console only links to the official vDS project.'
