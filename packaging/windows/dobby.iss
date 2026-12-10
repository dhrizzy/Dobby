; Dobby Windows installer (Inno Setup 6). Built by .github/workflows/release.yml:
;   iscc /DAppVersion=1.1.0 packaging\windows\dobby.iss
; Expects the PyInstaller output in dist\Dobby.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{1F751D9D-037B-440A-8BEF-C362EEB4C2AF}
AppName=Dobby
AppVersion={#AppVersion}
AppVerName=Dobby {#AppVersion}
AppPublisher=Dobby
AppPublisherURL=https://github.com/anerzome/Dobby
DefaultDirName={autopf}\Dobby
DefaultGroupName=Dobby
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\dist
OutputBaseFilename=Dobby-{#AppVersion}-Setup
SetupIconFile=..\..\dobby\assets\icon.ico
UninstallDisplayIcon={app}\Dobby.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "assoc"; Description: "Open .dobby project files with Dobby"; GroupDescription: "Files:"

[Files]
Source: "..\..\dist\Dobby\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Dobby"; Filename: "{app}\Dobby.exe"
Name: "{autodesktop}\Dobby"; Filename: "{app}\Dobby.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.dobby"; ValueType: string; ValueName: ""; ValueData: "Dobby.Project"; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Dobby.Project"; ValueType: string; ValueName: ""; ValueData: "Dobby project"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Dobby.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Dobby.exe,0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Dobby.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Dobby.exe"" ""%1"""; Tasks: assoc

[Run]
; The open-source FPGA toolchain is downloaded from GitHub with a progress window on first start.
Filename: "{app}\Dobby.exe"; Parameters: "--setup-toolchain"; Description: "Start Dobby and download the FPGA toolchain (~600 MB, recommended)"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Dobby.exe"; Description: "Start Dobby without downloading"; Flags: nowait postinstall skipifsilent unchecked
