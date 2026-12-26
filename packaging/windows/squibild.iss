; Squibild Windows 8.1 / 10 / 11 Installer (Inno Setup 6)
#ifndef MyAppVersion
  #define MyAppVersion "5.0.6"
#endif
#ifndef MySourceDir
  #define MySourceDir "..\..\dist\Squibild"
#endif
#ifndef MyOutputDir
  #define MyOutputDir "..\..\release-files-windows"
#endif
#ifndef MyIconFile
  #define MyIconFile "squibild.ico"
#endif
#ifndef MyLicenseFile
  #define MyLicenseFile "..\..\LICENSE"
#endif

[Setup]
AppId={{7B4D2E89-3C1A-4F6B-9E2D-5A8C1F4E7B23}
AppName=Squibild
AppVersion={#MyAppVersion}
AppVerName=Squibild {#MyAppVersion}
AppPublisher=Joseph Palmer
AppPublisherURL=https://github.com/jpalmercht-create/squibild
AppSupportURL=https://github.com/jpalmercht-create/squibild/issues
AppUpdatesURL=https://github.com/jpalmercht-create/squibild/releases
DefaultDirName={autopf}\Squibild
DefaultGroupName=Squibild
DisableProgramGroupPage=yes
LicenseFile={#MyLicenseFile}
OutputDir={#MyOutputDir}
OutputBaseFilename=Squibild-{#MyAppVersion}-windows-x64-setup
SetupIconFile={#MyIconFile}
UninstallDisplayIcon={app}\Squibild.exe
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
Name: "autostart"; Description: "Start Squibild automatically when Windows starts"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "{#MySourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Squibild"; Filename: "{app}\Squibild.exe"
Name: "{autodesktop}\Squibild"; Filename: "{app}\Squibild.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Squibild"; ValueData: """{app}\Squibild.exe"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\Squibild.exe"; Description: "{cm:LaunchProgram,Squibild}"; Flags: nowait postinstall skipifsilent
