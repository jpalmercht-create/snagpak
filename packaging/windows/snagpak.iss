; SnagPak Windows 8.1 / 10 / 11 Installer (Inno Setup 6)
#ifndef MyAppVersion
  #define MyAppVersion "4.0.0"
#endif
#ifndef MySourceDir
  #define MySourceDir "..\..\dist\SnagPak"
#endif
#ifndef MyOutputDir
  #define MyOutputDir "..\..\release-files-windows"
#endif
#ifndef MyIconFile
  #define MyIconFile "snagpak.ico"
#endif
#ifndef MyLicenseFile
  #define MyLicenseFile "..\..\LICENSE"
#endif

[Setup]
AppId={{7B4D2E89-3C1A-4F6B-9E2D-5A8C1F4E7B23}
AppName=SnagPak
AppVersion={#MyAppVersion}
AppVerName=SnagPak {#MyAppVersion}
AppPublisher=Joseph Palmer
AppPublisherURL=https://github.com/jpalmercht-create/snagpak
AppSupportURL=https://github.com/jpalmercht-create/snagpak/issues
AppUpdatesURL=https://github.com/jpalmercht-create/snagpak/releases
DefaultDirName={autopf}\SnagPak
DefaultGroupName=SnagPak
DisableProgramGroupPage=yes
LicenseFile={#MyLicenseFile}
OutputDir={#MyOutputDir}
OutputBaseFilename=SnagPak-{#MyAppVersion}-windows-x64-setup
SetupIconFile={#MyIconFile}
UninstallDisplayIcon={app}\SnagPak.exe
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
Name: "autostart"; Description: "Start SnagPak automatically when Windows starts"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "{#MySourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\SnagPak"; Filename: "{app}\SnagPak.exe"
Name: "{autodesktop}\SnagPak"; Filename: "{app}\SnagPak.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "SnagPak"; ValueData: """{app}\SnagPak.exe"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\SnagPak.exe"; Description: "{cm:LaunchProgram,SnagPak}"; Flags: nowait postinstall skipifsilent
