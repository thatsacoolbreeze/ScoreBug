; Inno Setup script for ScoreBug. Run build.py, which passes Version, Files and Out.
; It installs for the current user only, so Windows does not ask for an administrator.
#define Name "ScoreBug"
#define Site "https://github.com/thatsacoolbreeze/ScoreBug"

[Setup]
AppId={{7E0C4A52-3C1B-4E0B-9D5F-5B6A2F0E8C11}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version}
AppPublisher=Jake
AppPublisherURL={#Site}
AppSupportURL={#Site}/issues
AppUpdatesURL={#Site}/releases
VersionInfoVersion={#Version}
VersionInfoDescription=ScoreBug setup
DefaultDirName={autopf}\{#Name}
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#Out}
OutputBaseFilename=ScoreBug-{#Version}-Setup
SetupIconFile={#Files}\ScoreBug.ico
UninstallDisplayIcon={app}\ScoreBug.exe
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: desktop; Description: "Put a shortcut on the desktop"; Flags: unchecked
Name: startup; Description: "Start ScoreBug when I sign in to Windows"; Flags: unchecked

[InstallDelete]
; an update must not leave files of the version before it
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Files}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\ScoreBug.exe"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\ScoreBug.exe"; Tasks: desktop
Name: "{userstartup}\{#Name}"; Filename: "{app}\ScoreBug.exe"; Tasks: startup

[Run]
Filename: "{app}\ScoreBug.exe"; Description: "Start ScoreBug"; Flags: nowait postinstall skipifsilent
