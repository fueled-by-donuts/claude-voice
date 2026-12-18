# Sets Claude Voice up on Windows. Safe to run again.
#   powershell -ExecutionPolicy Bypass -File windows\install.ps1 [-NoApp]
#   1. copies the hook, its voice list and the read-aloud skill into ~\.claude
#   2. registers the Stop hook in ~\.claude\settings.json (backup kept next to it)
#   3. copies the island app, starts it at login and now (skip with -NoApp)
#   4. says whether an ElevenLabs key is stored; without one the Windows voice is used
param([switch]$NoApp)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$claude = if ($env:CLAUDE_DIR) { $env:CLAUDE_DIR } else { Join-Path $env:USERPROFILE ".claude" }

# The real python.exe: `python` is often a Microsoft Store stub that opens the Store instead.
function Find-Python {
    foreach ($name in @("python", "py")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        $probe = @("-c", "import sys; print(sys.executable)")
        if ($name -eq "py") { $probe = @("-3") + $probe }
        $out = "$(& $cmd.Source @probe 2>$null)".Trim()
        if ($LASTEXITCODE -eq 0 -and $out -and (Test-Path $out)) { return $out }
    }
    return $null
}

$python = Find-Python
if (-not $python) {
    Write-Host "Python 3 not found. Install it (winget install Python.Python.3.12, or python.org), then run this again."
    exit 1
}

$null = New-Item -ItemType Directory -Force -Path "$claude\hooks", "$claude\skills"
foreach ($f in "speak-reply.py", "test_speak_reply.py", "tts-voices.json") {
    Copy-Item "$root\hook\$f" "$claude\hooks\$f" -Force
}
Copy-Item "$root\skill\read-aloud" "$claude\skills" -Recurse -Force
Write-Host "OK hook and read-aloud skill copied into $claude"

& $python "$PSScriptRoot\register_hook.py" install "$claude\settings.json" $python "$claude\hooks\speak-reply.py"
if ($LASTEXITCODE -ne 0) { exit 1 }

if (-not $NoApp) {
    & $python -c "import tkinter" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "tkinter is missing, so there is no island. Reinstall Python with 'tcl/tk and IDLE' ticked. Replies are still read aloud."
    } else {
        $appDir = "$claude\claude-voice"
        $null = New-Item -ItemType Directory -Force -Path $appDir
        Copy-Item "$PSScriptRoot\claude_voice_overlay.pyw" "$appDir\claude_voice_overlay.pyw" -Force
        $pyw = Join-Path (Split-Path $python) "pythonw.exe"
        if (-not (Test-Path $pyw)) { $pyw = $python }
        $run = "`"$pyw`" `"$appDir\claude_voice_overlay.pyw`""
        Set-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "ClaudeVoice" -Value $run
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
