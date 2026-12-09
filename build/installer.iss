; Inno Setup 6 script — compiled by build\build.ps1 after PyInstaller.
; Per-user install (no admin for SoundBoard itself). VB-CABLE is NOT bundled (its license
; forbids redistribution): if it is missing, the installer downloads the official driver pack
; from vb-audio.com, checks VB-Audio's Authenticode signature and runs its setup elevated.

#ifndef AppName
  #define AppName "SoundBoard"
#endif
#ifndef AppGuid
  #define AppGuid "6C3B7B0E-5D0B-4E7A-9C8F-2F4E5B1A9D21"
#endif
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppExe "SoundBoard.exe"

[Setup]
AppId={{{#AppGuid}
AppName={#AppName}
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
AppPublisher={#AppName}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=SoundBoard-Setup
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.22000
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
english.DesktopIcon=สร้างไอคอนบนเดสก์ท็อป
english.CableTask=ติดตั้ง VB-CABLE (ไมค์เสมือน — จำเป็นสำหรับ “ยิงเสียงเข้าไมค์”) · ดาวน์โหลดจาก vb-audio.com อัตโนมัติ
english.CableGroup=ไมค์เสมือน:
english.CableDownloading=กำลังดาวน์โหลด VB-CABLE จาก vb-audio.com…
english.CableStatus=กำลังติดตั้ง VB-CABLE — กด “Yes” แล้วกดปุ่ม “Install Driver” ในหน้าต่าง VB-CABLE
english.CableBefore=ขั้นต่อไปจะติดตั้งไดรเวอร์ไมค์เสมือน VB-CABLE (VB-Audio Software, ฟรีสำหรับใช้ส่วนตัว)%n%n1. Windows จะถามสิทธิ์ผู้ดูแล → กด “Yes”%n2. ในหน้าต่าง VB-CABLE กดปุ่ม “Install Driver”%n3. เสร็จแล้วกด OK
english.CableFailed=ติดตั้ง VB-CABLE อัตโนมัติไม่สำเร็จ (%1)%n%nSoundBoard ยังใช้งานได้ (เล่นซาวด์ออกหูฟัง / อัดเสียง) แต่จะยิงเสียงเข้าไมค์ได้หลังติดตั้ง VB-CABLE%nเปิดหน้าดาวน์โหลดได้ตอนจบการติดตั้ง
english.CableDone=ติดตั้ง VB-CABLE แล้ว — แนะนำให้รีสตาร์ทเครื่องก่อนใช้ “ยิงเสียงเข้าไมค์”%nในแอปปลายทาง (Discord / Zoom / OBS / เกม) ให้เลือกไมค์เป็น “CABLE Output”
english.OpenCable=เปิดหน้าดาวน์โหลด VB-CABLE
english.Launch=เปิด SoundBoard

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"; Flags: unchecked
Name: "vbcable"; Description: "{cm:CableTask}"; GroupDescription: "{cm:CableGroup}"; Check: CableTaskVisible

[Files]
Source: "..\dist\SoundBoard\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "https://vb-audio.com/Cable/"; Description: "{cm:OpenCable}"; Flags: postinstall shellexec skipifsilent unchecked; Check: not VBCableInstalled
Filename: "{app}\{#AppExe}"; Description: "{cm:Launch}"; Flags: postinstall nowait skipifsilent
; in-app updates run the installer with /SILENT: relaunch the app automatically afterwards
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: WizardSilent

[UninstallRun]
Filename: "{sys}\reg.exe"; Parameters: "delete HKCU\Software\Microsoft\Windows\CurrentVersion\Run /v SoundBoard /f"; Flags: runhidden; RunOnceId: "RemoveAutostart"

[Code]
const
  RenderKey = 'SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render';
  DescProp = '{a45c254e-df1c-4efd-8020-67d146a850e0},2';
  NameProp = '{b3f8fa53-0004-438e-9003-51a46e139bfc},6';
  CableUrl1 = 'https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip';
  CableUrl2 = 'https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip';
  CableSigner = 'BUREL VINCENT';  { VB-Audio Software's code-signing identity }

var
  DownloadPage: TDownloadWizardPage;
  CableZip: String;
  CableInstalledNow: Boolean;

function HasCableIn(RootKey: Integer): Boolean;
var
  Names: TArrayOfString;
  I: Integer;
  V: String;
begin
  Result := False;
  if not RegGetSubkeyNames(RootKey, RenderKey, Names) then Exit;
  for I := 0 to GetArrayLength(Names) - 1 do
  begin
    V := '';
    if RegQueryStringValue(RootKey, RenderKey + '\' + Names[I] + '\Properties', DescProp, V) and (Pos('CABLE Input', V) > 0) then
    begin Result := True; Exit; end;
    if RegQueryStringValue(RootKey, RenderKey + '\' + Names[I] + '\Properties', NameProp, V) and (Pos('VB-Audio Virtual Cable', V) > 0) then
    begin Result := True; Exit; end;
  end;
end;

function VBCableInstalled: Boolean;
begin
  Result := HasCableIn(HKLM64) or HasCableIn(HKLM32);
end;

{ Offer the VB-CABLE task only in interactive installs when it is missing
  (silent in-app updates never pop up a driver install). }
function CableTaskVisible: Boolean;
begin
  Result := (not WizardSilent) and (not VBCableInstalled);
end;

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), CustomMessage('CableDownloading'), nil);
end;

function TryDownload(const Url: String): Boolean;
begin
  Result := False;
  DownloadPage.Clear;
  DownloadPage.Add(Url, 'vbcable.zip', '');
  DownloadPage.Show;
  try
    try
      DownloadPage.Download;
      Result := True;
    except
      Log('VB-CABLE download failed from ' + Url + ': ' + GetExceptionMessage);
    end;
  finally
    DownloadPage.Hide;
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = wpReady then
  begin
    CableZip := '';
    if WizardIsTaskSelected('vbcable') then
    begin
      if TryDownload(CableUrl1) or TryDownload(CableUrl2) then
        CableZip := ExpandConstant('{tmp}\vbcable.zip')
      else
        MsgBox(FmtMessage(CustomMessage('CableFailed'), ['ดาวน์โหลดไม่ได้ — ตรวจอินเทอร์เน็ต']), mbError, MB_OK);
    end;
  end;
end;

function PowerShell(const Script: String): Integer;
var
  Code: Integer;
begin
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
              '-NoProfile -ExecutionPolicy Bypass -Command "' + Script + '"',
              '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Code := -1;
  Result := Code;
end;

procedure InstallCable;
var
  Dir, Setup: String;
  Code: Integer;
begin
  Dir := ExpandConstant('{tmp}\vbcable');
  Setup := Dir + '\VBCABLE_Setup_x64.exe';
  WizardForm.StatusLabel.Caption := CustomMessage('CableStatus');
  if PowerShell('Expand-Archive -LiteralPath ''' + CableZip + ''' -DestinationPath ''' + Dir + ''' -Force') <> 0 then
  begin
    MsgBox(FmtMessage(CustomMessage('CableFailed'), ['แตกไฟล์ไม่ได้']), mbError, MB_OK);
    Exit;
  end;
  { only run it if it is genuinely signed by VB-Audio }
  if PowerShell('$s = Get-AuthenticodeSignature -LiteralPath ''' + Setup + '''; ' +
                'if ($s.Status -eq ''Valid'' -and $s.SignerCertificate.Subject -like ''*' + CableSigner + '*'') { exit 0 } else { exit 3 }') <> 0 then
  begin
    MsgBox(FmtMessage(CustomMessage('CableFailed'), ['ลายเซ็นดิจิทัลของไฟล์ไม่ถูกต้อง']), mbError, MB_OK);
    Exit;
  end;
  MsgBox(CustomMessage('CableBefore'), mbInformation, MB_OK);
  if not ShellExec('runas', Setup, '', Dir, SW_SHOWNORMAL, ewWaitUntilTerminated, Code) then
  begin
    MsgBox(FmtMessage(CustomMessage('CableFailed'), [SysErrorMessage(Code)]), mbError, MB_OK);
    Exit;
  end;
  if VBCableInstalled then
  begin
    CableInstalledNow := True;
    MsgBox(CustomMessage('CableDone'), mbInformation, MB_OK);
  end
  else
    MsgBox(FmtMessage(CustomMessage('CableFailed'), ['ยังไม่ได้กด Install Driver หรือถูกยกเลิก']), mbError, MB_OK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and (CableZip <> '') then
    InstallCable;
end;

{ new audio driver: suggest a restart so Windows lists CABLE Input everywhere }
function NeedRestart: Boolean;
begin
  Result := CableInstalledNow;
end;
