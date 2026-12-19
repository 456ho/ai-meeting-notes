[Setup]
AppName=AI Meeting Notes
AppVersion=1.0.0
AppPublisher=AI Meeting Notes
DefaultDirName={autopf}\AI Meeting Notes
DefaultGroupName=AI Meeting Notes
OutputDir=installer_output
OutputBaseFilename=AI_Meeting_Notes_Setup
SetupIconFile=app_icon.ico
UninstallDisplayIcon={app}\AI Meeting Notes.exe
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 바로가기 생성"; GroupDescription: "추가 옵션:"
Name: "startupicon"; Description: "Windows 시작 시 자동 실행"; GroupDescription: "추가 옵션:"

[Files]
Source: "dist\AI Meeting Notes\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\AI Meeting Notes"; Filename: "{app}\AI Meeting Notes.exe"; IconFilename: "{app}\AI Meeting Notes.exe"
Name: "{group}\AI Meeting Notes 제거"; Filename: "{uninstallexe}"
Name: "{autodesktop}\AI Meeting Notes"; Filename: "{app}\AI Meeting Notes.exe"; Tasks: desktopicon; IconFilename: "{app}\AI Meeting Notes.exe"
Name: "{userstartup}\AI Meeting Notes"; Filename: "{app}\AI Meeting Notes.exe"; Tasks: startupicon

[Run]
Filename: "{app}\AI Meeting Notes.exe"; Description: "AI Meeting Notes 실행"; Flags: nowait postinstall skipifsilent
