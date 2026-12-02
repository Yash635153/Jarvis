; setup.iss — Inno Setup 6 script for JARVIS v4.0.0
; Build with:  iscc setup.iss   (from the jarvis-installer folder)
; Output: Output\Setup-JARVIS-4.0.0.exe
; The PyInstaller build (dist\JARVIS\) must exist first — run build.bat
; or the GitHub Actions workflow, which does both steps in order.
; Keys are NEVER bundled: the app reads them from %APPDATA%\JARVIS
; (see jarvis_paths.py) and migrates existing C:\Jarvis keys on first run.

#define MyAppName "JARVIS"
#define MyAppVersion "4.0.0"
#define MyAppPublisher "Mini Masala"
#define MyAppExeName "JARVIS.exe"

[Setup]
AppId={{706023E6-9AB3-4EE5-BB3B-3F3EF2624887}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
; User can choose the install location (DefaultDirName + dir page).
DisableDirPage=no
DisableProgramGroupPage=no
; The installer needs admin rights to write to Program Files.
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=Output
OutputBaseFilename=Setup-JARVIS-4.0.0
SetupIconFile=..\jarvis-v4\jarvis.ico
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
VersionInfoVersion=4.0.0.0
VersionInfoDescription=JARVIS desktop assistant
VersionInfoCopyright=Mini Masala

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startupicon"; Description: "Start JARVIS automatically when Windows starts (runs in the tray)"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checked

[Files]
Source: "dist\JARVIS\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\JARVIS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
; Startup shortcut launches hidden in the tray.
Name: "{userstartup}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--tray"; Tasks: startupicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Do NOT delete %APPDATA%\JARVIS on uninstall — that is where the
; user's keys, chat history and settings live. Uninstall removes
; only the Program Files copy.
Type: filesandordirs; Name: "{app}"
