# Builds dist\Claude-Voice-Setup.exe. Needs Inno Setup 6 (choco install innosetup).
#   powershell -ExecutionPolicy Bypass -File windows\installer\build.ps1 [-Version 1.2.3]
param([string]$Version = "0.0.0")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # the progress bar makes the download many times slower
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$dist = Join-Path $root "dist"

# A relocatable Python with tkinter, pinned by hash.
$tag = "20261215"
$file = "cpython-3.13.18+$tag-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
$sha = "8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932"

$null = New-Item -ItemType Directory -Force -Path $dist
$archive = Join-Path $dist "python.tar.gz"
Invoke-WebRequest -UseBasicParsing -OutFile $archive `
    "https://github.com/astral-sh/python-build-standalone/releases/download/$tag/$($file.Replace('+', '%2B'))"
if ((Get-FileHash $archive -Algorithm SHA256).Hash -ne $sha) { throw "The Python download does not match its pinned hash." }
if (Test-Path "$dist\python") { Remove-Item -Recurse -Force "$dist\python" }
& "$env:SystemRoot\System32\tar.exe" -xzf $archive -C $dist
if ($LASTEXITCODE -ne 0) { throw "Could not unpack Python." }
# Parts Claude Voice never uses.
foreach ($d in "include", "libs", "Scripts", "Lib\site-packages", "Lib\ensurepip", "Lib\idlelib", "Lib\test") {
    Remove-Item -Recurse -Force "$dist\python\$d" -ErrorAction SilentlyContinue
}

$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { throw "Inno Setup 6 not found. Install it: choco install innosetup" }
& $iscc /Qp "/DVersion=$Version" "$PSScriptRoot\claude-voice.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed." }
Write-Host "Built $dist\Claude-Voice-Setup.exe ($Version)"
