[Setup]
AppId=Biosphere-CPU-Dev
AppName=Biosphere CPU Development
AppVersion=0.1.0-dev
AppPublisher=Biosphere contributors
AppPublisherURL=https://github.com/kalewicker/Biosphere
DefaultDirName={localappdata}\Programs\Biosphere-CPU-Dev
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
DisableProgramGroupPage=yes
DisableDirPage=no
UsePreviousAppDir=no
UsePreviousSetupType=no
UninstallDisplayName=Biosphere CPU Development
OutputDir=.
OutputBaseFilename=Biosphere-CPU-x64-dev
Compression=lzma2
SolidCompression=yes
CloseApplications=no
RestartApplications=no

[Types]
Name: "full"; Description: "All CPU workers and analysis SDK"
Name: "minimal"; Description: "Compiler and Life example"
Name: "custom"; Description: "Choose components"; Flags: iscustom

[Components]
Name: "core"; Description: "Recipe compiler, diagnostics and sample observer source"; Types: full minimal custom; Flags: fixed
Name: "life"; Description: "Life and offline example"; Types: full minimal
Name: "field"; Description: "Gray-Scott field"; Types: full
Name: "hypergraph"; Description: "Ordered hypergraph"; Types: full
Name: "neural"; Description: "Developmental neural worker"; Types: full
Name: "rules"; Description: "Binary rule worker"; Types: full
Name: "projection"; Description: "Projection worker"; Types: full
Name: "trace"; Description: "Causal trace worker"; Types: full
Name: "analysis"; Description: "Analysis SDK and Python client"; Types: full

[Files]
#include "payload.iss"

[INI]
Filename: "{app}\components.ini"; Section: "Biosphere"; Key: "selected"; String: "{code:Selection}"; Flags: uninsdeletesectionifempty uninsdeleteentry

[UninstallDelete]
Type: files; Name: "{app}\components.ini"

[Code]
function Selection(Param: String): String;
begin
  Result := WizardSelectedComponents(False);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if RegKeyExists(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\Biosphere-CPU-Dev_is1') then
    Result := 'Uninstall the existing Biosphere CPU Development kit first.'
  else if DirExists(ExpandConstant('{app}')) or FileExists(ExpandConstant('{app}')) then
    Result := 'Choose a new directory. To replace a previous installation, uninstall it first.';
end;
