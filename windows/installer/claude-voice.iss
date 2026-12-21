; Claude-Voice-Setup.exe: a per-user installer (no admin prompt) with its own Python inside.
; It puts the files in place, then runs windows\install.ps1. Build with windows\installer\build.ps1.
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId=FueledByDonuts.ClaudeVoice
AppName=Claude Voice
AppVersion={#Version}
AppPublisher=Fueled by Donuts
AppPublisherURL=https://claude-voice.fueledbydonuts.ai
DefaultDirName={localappdata}\Programs\Claude Voice
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\..\LICENSE
OutputDir=..\..\dist
OutputBaseFilename=Claude-Voice-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
SetupLogging=yes

[Files]
Source: "..\..\dist\python\*"; DestDir: "{app}\python"; Flags: recursesubdirs ignoreversion
Source: "..\..\hook\*"; Excludes: "__pycache__"; DestDir: "{app}\hook"; Flags: ignoreversion
Source: "..\..\pill\claude_voice_overlay.pyw"; DestDir: "{app}\pill"; Flags: ignoreversion
Source: "..\..\skill\*"; DestDir: "{app}\skill"; Flags: recursesubdirs ignoreversion
Source: "..\*.ps1"; DestDir: "{app}\windows"; Flags: ignoreversion

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\uninstall.ps1"" -Python ""{app}\python\python.exe"""; Flags: runhidden waituntilterminated; RunOnceId: "RemoveClaudeVoice"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Messages]
FinishedLabelNoIcons=Claude Voice is ready. Your next Claude Code reply will be read out loud.

[Code]
function PowerShell(Args: String): Integer;
begin
  { Logs what the script prints; SetupLogging keeps the log in %TEMP%. }
  if not ExecAndLogOutput(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
                          '-NoProfile -ExecutionPolicy Bypass ' + Args, '', SW_HIDE, ewWaitUntilTerminated, Result, nil) then
    Result := -1;
end;

{ The island runs on the bundled Python, so an upgrade can't replace those files while it is open. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  PowerShell('-Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -like ''python*'' -and ($_.CommandLine -like ''*claude_voice_overlay.pyw*'' -or $_.CommandLine -like ''*speak-reply.py*'') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; Start-Sleep -Milliseconds 500"');
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if CurStep = ssPostInstall then begin
    Code := PowerShell('-File "' + ExpandConstant('{app}\windows\install.ps1') + '" -Python "' + ExpandConstant('{app}\python\python.exe') + '"');
    if Code <> 0 then
      RaiseException('The files are installed, but Claude Voice could not be connected to Claude Code (code ' + IntToStr(Code) + '). Check that .claude\settings.json in your user folder is valid JSON, then run this installer again. The log is ' + ExpandConstant('{log}'));
  end;
end;
