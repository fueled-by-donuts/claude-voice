# Removes what install.ps1 added. Leaves your voice list (~\.claude\tts-voices.json) and the stored ElevenLabs key.
$ErrorActionPreference = "Continue"
$claude = if ($env:CLAUDE_DIR) { $env:CLAUDE_DIR } else { Join-Path $env:USERPROFILE ".claude" }

Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*claude_voice_overlay.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "ClaudeVoice" -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "$claude\claude-voice", "$claude\skills\read-aloud" -ErrorAction SilentlyContinue
foreach ($f in "speak-reply.py", "test_speak_reply.py", "tts-voices.json") {
    Remove-Item -Force "$claude\hooks\$f" -ErrorAction SilentlyContinue
}
$python = (Get-Command python, py -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if ($python) {
    & $python "$PSScriptRoot\register_hook.py" uninstall "$claude\settings.json"
}
Write-Host "Claude Voice removed."
