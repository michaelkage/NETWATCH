#define MyAppName "NETWATCH"
#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif
#define MyAppPublisher "NETWATCH"

[Setup]
AppId={{A1C9E8C7-5A6D-4E6C-9B8C-5A5B2D44E901}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\NETWATCH
DefaultGroupName=NETWATCH
OutputDir=..\..
OutputBaseFilename=NETWATCH-windows-x64-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
UninstallDisplayIcon={app}\Netwatch.exe
SetupLogging=yes
CloseApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\..\dist\Netwatch\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\NETWATCH"; Filename: "{app}\Netwatch.exe"
Name: "{autodesktop}\NETWATCH"; Filename: "{app}\Netwatch.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Netwatch.exe"; Description: "Launch NETWATCH"; Flags: postinstall nowait skipifsilent
