; Inno Setup Script for EvoFox Play 2 Companion
#define MyAppName "EvoFox Play 2 Companion"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "EvoFox Companion"
#define MyAppExeName "EvoFoxPlay2Companion.exe"

[Setup]
AppId={{9F4F1042-807E-4359-9FB0-6559B3519328}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
DisableWelcomePage=no
LicenseFile=..\LICENSE.txt
OutputDir=..\dist
OutputBaseFilename=EvoFoxPlay2CompanionSetup
SetupIconFile=..\assets\evofox_play2.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
#ifdef ViGEmMsiPath
Name: "vigembus"; Description: "Install ViGEmBus Virtual Gamepad Driver (recommended for Xbox 360 / DS4 remapping)"; GroupDescription: "Drivers:"; Check: not IsViGEmBusInstalled
#endif

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\assets\evofox_play2.ico"; DestDir: "{app}"; Flags: ignoreversion
#ifdef ViGEmMsiPath
Source: "{#ViGEmMsiPath}"; DestDir: "{tmp}"; Flags: deleteafterinstall; Tasks: vigembus
#endif

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\evofox_play2.ico"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\evofox_play2.ico"; Tasks: desktopicon

[Run]
#ifdef ViGEmMsiPath
Filename: "msiexec.exe"; Parameters: "/i ""{tmp}\ViGEmBusSetup_x64.msi"""; StatusMsg: "Installing ViGEmBus Virtual Gamepad Driver..."; Tasks: vigembus; Flags: waituntilterminated
#endif
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
function IsViGEmBusInstalled(): Boolean;
begin
  Result := RegKeyExists(HKEY_LOCAL_MACHINE, 'SYSTEM\CurrentControlSet\Services\ViGEmBus');
end;
