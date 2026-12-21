# Removes what install.ps1 added. Leaves your voice list (~\.claude\tts-voices.json) and the stored ElevenLabs key.
param([string]$Python)
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\common.ps1"
$claude = if ($env:CLAUDE_DIR) { $env:CLAUDE_DIR } else { Join-Path $env:USERPROFILE ".claude" }

Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*claude_voice_overlay.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "ClaudeVoice" -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "$claude\claude-voice", "$claude\skills\read-aloud" -ErrorAction SilentlyContinue
foreach ($f in "speak-reply.py", "test_speak_reply.py", "tts-voices.json") {
    Remove-Item -Force "$claude\hooks\$f" -ErrorAction SilentlyContinue
}
if (-not $Python) { $Python = Find-Python }
if (-not $python) {
    Write-Host "Python not found, so the Stop hook in $claude\settings.json was not removed. Delete the speak-reply.py entry by hand."
    exit 1
}
& $python "$root\hook\register_hook.py" uninstall "$claude\settings.json"
if ($LASTEXITCODE -ne 0) { Write-Host "Could not edit settings.json; remove the speak-reply.py hook by hand."; exit 1 }
Write-Host "Claude Voice removed."
