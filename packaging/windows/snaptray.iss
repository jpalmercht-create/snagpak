; SnapTray Windows 8.1 / 10 / 11 Installer (Inno Setup 6)
#ifndef MyAppVersion
  #define MyAppVersion "3.4.7"
#endif
#ifndef MySourceDir
  #define MySourceDir "..\..\dist\SnapTray"
#endif
#ifndef MyOutputDir
  #define MyOutputDir "..\..\release-files-windows"
#endif
#ifndef MyIconFile
  #define MyIconFile "snaptray.ico"
#endif
#ifndef MyLicenseFile
  #define MyLicenseFile "..\..\LICENSE"
#endif

[Setup]
AppId={{9A7D6B14-5E2C-4C4E-8F7A-3C4A9B1E2D81}
AppName=SnapTray
AppVersion={#MyAppVersion}
AppVerName=SnapTray {#MyAppVersion}
AppPublisher=Joseph Palmer
AppPublisherURL=https://github.com/jpalmercht-create/snaptray
AppSupportURL=https://github.com/jpalmercht-create/snaptray/issues
AppUpdatesURL=https://github.com/jpalmercht-create/snaptray/releases
DefaultDirName={autopf}\SnapTray
DefaultGroupName=SnapTray
DisableProgramGroupPage=yes
LicenseFile={#MyLicenseFile}
OutputDir={#MyOutputDir}
OutputBaseFilename=SnapTray-{#MyAppVersion}-windows-x64-setup
SetupIconFile={#MyIconFile}
UninstallDisplayIcon={app}\SnapTray.exe
; Windows 8.1 (6.3), Windows 10, Windows 11 (64-bit)
MinVersion=6.3
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Per-user install by default (no admin UAC prompt required); admins may still choose All Users
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "autostart"; Description: "Start SnapTray automatically when Windows starts"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "{#MySourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\SnapTray"; Filename: "{app}\SnapTray.exe"
Name: "{autodesktop}\SnapTray"; Filename: "{app}\SnapTray.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "SnapTray"; ValueData: """{app}\SnapTray.exe"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\SnapTray.exe"; Description: "{cm:LaunchProgram,SnapTray}"; Flags: nowait postinstall skipifsilent
