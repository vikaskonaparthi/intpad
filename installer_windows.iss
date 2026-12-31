; Inno Setup script for IntPad (Windows installer).
; build_windows.ps1 builds the app folder and then runs this script.

#define AppName "IntPad++"
#define AppVersion "1.0.20"
#define AppPublisher "Vikas"
#define AppExe "IntPad.exe"

[Setup]
AppId={{A724AFC8-08CE-400E-B5D6-FC85E903153C}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
VersionInfoVersion=1.0.20.0
VersionInfoDescription=IntPad++ - Notepad++ style editor with smart search
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=IntPad++-Setup
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
#ifdef Sign
SignTool=intpad
SignedUninstaller=yes
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"

Name: "mdopenwith"; Description: "Show IntPad++ under 'Open with' for Markdown files"; GroupDescription: "File types:"

[Registry]
; adds a choice under "Open with"; the current default app is left alone
Root: HKA; Subkey: "Software\Classes\IntPad.Markdown"; ValueType: string; ValueData: "Markdown file"; Flags: uninsdeletekey; Tasks: mdopenwith
Root: HKA; Subkey: "Software\Classes\IntPad.Markdown\DefaultIcon"; ValueType: string; ValueData: "{app}\{#AppExe},0"; Tasks: mdopenwith
Root: HKA; Subkey: "Software\Classes\IntPad.Markdown\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: mdopenwith
Root: HKA; Subkey: "Software\Classes\.md\OpenWithProgids"; ValueType: string; ValueName: "IntPad.Markdown"; ValueData: ""; Flags: uninsdeletevalue; Tasks: mdopenwith
Root: HKA; Subkey: "Software\Classes\.markdown\OpenWithProgids"; ValueType: string; ValueName: "IntPad.Markdown"; ValueData: ""; Flags: uninsdeletevalue; Tasks: mdopenwith

[Files]
Source: "build\windows\IntPad\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[Code]
// The program files are always removed. Settings, the search index, version
// history and unsaved-tab backups are removed only if the user says so. The
// notes folder is never touched.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  if CurUninstallStep <> usPostUninstall then
    exit;
  Data := ExpandConstant('{userappdata}\IntPad');
  if DirExists(Data) then
    if SuppressibleMsgBox('Also delete IntPad++ settings, search index, ' +
        'version history and unsaved tabs?' + #13#10 + #13#10 +
        'Your saved notes and files are kept either way.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(Data, True, True, True);
end;
