# Sets Claude Voice up on Windows. Safe to run again.
#   powershell -ExecutionPolicy Bypass -File windows\install.ps1 [-NoApp] [-Python PATH]
#   1. copies the hook, its voice list and the read-aloud skill into ~\.claude
#   2. registers the Stop hook in ~\.claude\settings.json (backup kept next to it)
#   3. copies the island app, starts it at login and now (skip with -NoApp)
#   4. says whether an ElevenLabs key is stored; without one the Windows voice is used
#   -Python: use this python.exe instead of the one on PATH (the .exe installer brings its own)
param([switch]$NoApp, [string]$Python)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$claude = if ($env:CLAUDE_DIR) { $env:CLAUDE_DIR } else { Join-Path $env:USERPROFILE ".claude" }

. "$PSScriptRoot\common.ps1"

$bundled = [bool]$Python
if (-not $bundled) { $Python = Find-Python }
if (-not $python) {
    Write-Host "Python 3 not found. Install it (winget install Python.Python.3.12, or python.org), then run this again."
    exit 1
}

$null = New-Item -ItemType Directory -Force -Path "$claude\hooks", "$claude\skills"
foreach ($f in "speak-reply.py", "test_speak_reply.py", "tts-voices.json") {
    Copy-Item "$root\hook\$f" "$claude\hooks\$f" -Force
}
Copy-Item "$root\skill\read-aloud" "$claude\skills" -Recurse -Force
if ($bundled) {
    # There may be no `python` on PATH, so the skill has to name ours. ReadAllText/WriteAllText keep it UTF-8 without a BOM.
    $skill = "$claude\skills\read-aloud\SKILL.md"
    $text = [IO.File]::ReadAllText($skill)
    $fixed = $text.Replace('| python "', "| & `"$Python`" `"")
    if ($fixed -eq $text) { Write-Host "The read-aloud skill no longer has the line this installer rewrites."; exit 1 }
    [IO.File]::WriteAllText($skill, $fixed)
}
Write-Host "OK hook and read-aloud skill copied into $claude"

& $python "$root\hook\register_hook.py" install "$claude\settings.json" $python "$claude\hooks\speak-reply.py"
if ($LASTEXITCODE -ne 0) { exit 1 }

if (-not $NoApp) {
    $ErrorActionPreference = "Continue"
    & $python -c "import tkinter" 2>$null
    $hasTk = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = "Stop"
    if (-not $hasTk) {
        Write-Host "tkinter is missing, so there is no island. Reinstall Python with 'tcl/tk and IDLE' ticked. Replies are still read aloud."
    } else {
        $appDir = "$claude\claude-voice"
        $null = New-Item -ItemType Directory -Force -Path $appDir
        Copy-Item "$root\pill\claude_voice_overlay.pyw" "$appDir\claude_voice_overlay.pyw" -Force
        $pyw = Join-Path (Split-Path $python) "pythonw.exe"
        if (-not (Test-Path $pyw)) { $pyw = $python }
        $run = "`"$pyw`" `"$appDir\claude_voice_overlay.pyw`""
        $runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
        if (-not (Test-Path $runKey)) { $null = New-Item -Path $runKey }  # a new Windows account has none
        Set-ItemProperty -Path $runKey -Name "ClaudeVoice" -Value $run
        Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*claude_voice_overlay.pyw*" } |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
        Start-Process -FilePath $pyw -ArgumentList "`"$appDir\claude_voice_overlay.pyw`""
        Write-Host "OK island started, and set to start at login"
    }
}

if ($env:ELEVENLABS_API_KEY -or ((cmdkey /list:elevenlabs) -match "Target:")) {
    Write-Host "OK ElevenLabs key found"
} else {
    Write-Host "No ElevenLabs key: replies use the Windows voice. For ElevenLabs voices, run:"
    Write-Host "    cmdkey /generic:elevenlabs /user:elevenlabs /pass:YOUR_KEY"
}
Write-Host "Done. Your next Claude Code reply will be read out loud."
