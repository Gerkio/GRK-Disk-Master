; ============================================================
;  GRK Disk Master Pro — Inno Setup installer script
;
;  Build the executable first, then compile this script:
;     pyinstaller GRK_Disk_Master.spec --clean --noconfirm
;     iscc installer.iss            (Inno Setup 6+)
;
;  Produces: dist\installer\GRK_Disk_Master_Setup.exe
; ============================================================

#define AppName "GRK Disk Master Pro"
#define AppVersion "2.0.0"
#define AppPublisher "GRK Studio"
#define AppExeName "GRK_Disk_Master.exe"
#define AppURL "https://github.com/Gerkio/GRKDataRecovery"

[Setup]
AppId={{8C2F1A7E-3B5D-4E9A-9C21-GRKDISKMASTER}}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
DefaultDirName={autopf}\GRK Disk Master
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=dist\installer
OutputBaseFilename=GRK_Disk_Master_Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; The app needs administrator rights for sector-level disk access.
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExeName}
SetupIconFile=

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; PyInstaller produces a single-file exe at dist\GRK_Disk_Master.exe
Source: "dist\{#AppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion isreadme
Source: "CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Settings/logs live in %APPDATA%\GRKDataRecovery and are intentionally NOT
; removed on uninstall (preserve scan checkpoints/history). Remove manually if
; a full wipe is desired.
