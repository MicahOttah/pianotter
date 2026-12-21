# Install the self-contained zipapp on Windows (creates pianotter.pyz + pianotter.cmd).
param(
    [string]$Dest = ""
)
$ErrorActionPreference = "Stop"
$Dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Src = Join-Path $Dir "..\dist\pianotter.pyz"
if (-not (Test-Path $Src)) {
    Write-Error "Missing $Src; run tools\build.ps1 first."
    exit 1
}
if ([string]::IsNullOrWhiteSpace($Dest)) {
    $Dest = Join-Path $HOME "bin"
}
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
$Pyz = Join-Path $Dest "pianotter.pyz"
Copy-Item -Force $Src $Pyz
$Cmd = Join-Path $Dest "pianotter.cmd"
Set-Content -Path $Cmd -Encoding ascii -Value "@echo off`r`npython `"%~dp0pianotter.pyz`" %*"
Write-Host "Installed $Pyz and $Cmd"
