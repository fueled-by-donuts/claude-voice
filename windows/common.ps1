# Shared by install.ps1 and uninstall.ps1 (dot-sourced).

# The real python.exe: `python` is often a Microsoft Store stub that opens the Store instead.
# Native stderr is silenced under "Continue": Windows PowerShell 5.1 turns it into a terminating
# error when $ErrorActionPreference is "Stop".
function Find-Python {
    $saved = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        foreach ($name in @("python", "py")) {
            $cmd = Get-Command $name -ErrorAction SilentlyContinue
            if (-not $cmd) { continue }
            $probe = @("-c", "import sys; print(sys.executable)")
            if ($name -eq "py") { $probe = @("-3") + $probe }
            $out = "$(& $cmd.Source @probe 2>$null)".Trim()
            if ($LASTEXITCODE -eq 0 -and $out -and (Test-Path $out)) { return $out }
        }
        return $null
    } finally {
        $ErrorActionPreference = $saved
    }
}
