; Inno Setup 6 script — compiled by build\build.ps1 after PyInstaller.
; Per-user install (no admin). VB-CABLE is NOT bundled (its license forbids redistribution):
; we only detect it and offer to open the download page.

#define AppName "SoundBoard"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppExe "SoundBoard.exe"

[Setup]
AppId={{6C3B7B0E-5D0B-4E7A-9C8F-2F4E5B1A9D21}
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
english.CableTitle=ยังไม่พบไมค์เสมือน VB-CABLE
english.CableDesc=จำเป็นสำหรับการ “ยิงเสียงเข้าไมค์”
english.CableBody=SoundBoard ส่งเสียงเข้าแอปอื่น (Discord / Zoom / OBS / เกม) ผ่าน VB-CABLE (VB-Audio Virtual Cable) ซึ่งต้องติดตั้งแยกต่างหาก (ฟรีสำหรับใช้ส่วนตัว)%n%n1. ดาวน์โหลดและติดตั้ง VB-CABLE จาก https://vb-audio.com/Cable/%n2. รีสตาร์ทเครื่อง%n3. ในแอปปลายทาง เลือกไมค์เป็น “CABLE Output”%n%nไม่ติดตั้งตอนนี้ก็ได้ — ยังเล่นซาวด์ออกหูฟังและอัดเสียงได้ตามปกติ
english.OpenCable=เปิดหน้าดาวน์โหลด VB-CABLE
english.Launch=เปิด SoundBoard

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"; Flags: unchecked

[Files]
Source: "..\dist\SoundBoard\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "https://vb-audio.com/Cable/"; Description: "{cm:OpenCable}"; Flags: postinstall shellexec skipifsilent; Check: not VBCableInstalled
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

var
  CablePage: TOutputMsgWizardPage;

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

procedure InitializeWizard;
begin
  CablePage := CreateOutputMsgPage(wpReady, CustomMessage('CableTitle'), CustomMessage('CableDesc'), CustomMessage('CableBody'));
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (CablePage <> nil) and (PageID = CablePage.ID) and VBCableInstalled;
end;
