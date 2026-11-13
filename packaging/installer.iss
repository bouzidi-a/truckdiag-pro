; Inno Setup script for TruckDiag Pro (stage 13).
; Build the app first:  pyinstaller packaging/truckdiag.spec   (-> dist\TruckDiagPro\)
; Then compile this with Inno Setup (ISCC.exe packaging\installer.iss).

#define MyAppName "TruckDiag Pro"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "bouzidi-a"
#define MyAppExeName "TruckDiagPro.exe"

[Setup]
AppId={{B0A3D1E2-7C44-4F9A-9E21-TRUCKDIAGPRO01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\TruckDiagPro
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputBaseFilename=TruckDiagPro-{#MyAppVersion}-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
; Unsigned v1 (owner decision): Windows SmartScreen may warn on first run.
LicenseFile=..\LICENSE
InfoBeforeFile=..\THIRD_PARTY_NOTICES.md

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Messages]
english.WelcomeLabel2=TruckDiag Pro is a diagnostics-only, listen-only J1939 tool. It never writes to a vehicle. Setup will install it on your computer.
french.WelcomeLabel2=TruckDiag Pro est un outil J1939 de diagnostic uniquement, en écoute seule. Il n'écrit jamais dans un véhicule. L'assistant va l'installer sur votre ordinateur.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; The whole PyInstaller one-folder output.
Source: "..\dist\TruckDiagPro\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; User data (settings, database, logs, reports) lives in %LOCALAPPDATA%\TruckDiagPro and is kept by default.
; It is removed only if the user asks during uninstall (see [Code]).

[Code]
var
  RemoveDataCheckbox: TNewCheckBox;

procedure InitializeUninstallProgressForm();
begin
  // Leave user data in place by default; the user can tick the box to remove it.
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: string;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\TruckDiagPro');
    if MsgBox('Also delete your TruckDiag Pro data (settings, database, logs, reports) in ' + DataDir + '?',
              mbConfirmation, MB_YESNO) = IDYES then
      DelTree(DataDir, True, True, True);
  end;
end;
