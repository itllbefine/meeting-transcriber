#ifndef BuildId
#define BuildId "local"
#endif
[Setup]
AppId={{777E228C-5A2F-4D40-A343-825C40F360C2}
AppName=Meeting Transcriber
AppVersion=0.1.0
AppVerName=Meeting Transcriber 0.1 test ({#BuildId})
DefaultDirName={localappdata}\Programs\Meeting Transcriber
DefaultGroupName=Meeting Transcriber
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\..\dist\windows-installer
OutputBaseFilename=Meeting-Transcriber-Windows-x64-Setup
Compression=lzma2/fast
SolidCompression=yes
ChangesEnvironment=yes
UninstallDisplayIcon={app}\versions\{#BuildId}\meeting-recorder.exe
WizardStyle=modern
CloseApplications=yes

[Files]
Source: "..\..\dist\windows-installer\payload\*"; DestDir: "{app}\versions\{#BuildId}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\dist\windows-installer\meeting-recorder.cmd"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\dist\windows-installer\small\*"; DestDir: "{localappdata}\Meeting Transcriber\models\small"; Flags: onlyifdoesntexist uninsneveruninstall recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Meeting Transcriber Terminal"; Filename: "{cmd}"; Parameters: "/K """"{app}\meeting-recorder.cmd"" --help"""; WorkingDir: "{userdocs}"
Name: "{group}\Uninstall Meeting Transcriber"; Filename: "{uninstallexe}"

[Code]
const StateKey = 'Software\MeetingTranscriberSetup';
function HasEntry(Value, Entry: String): Boolean;
var Part: String; P: Integer;
begin
  Result := False;
  while Value <> '' do begin
    P := Pos(';', Value);
    if P = 0 then P := Length(Value) + 1;
    Part := Copy(Value, 1, P - 1);
    Delete(Value, 1, P);
    if CompareText(Trim(Part), Entry) = 0 then begin
      Result := True;
      Exit;
    end;
  end;
end;
function WithoutEntry(Value, Entry: String): String;
var Part: String; P: Integer; More, Kept: Boolean;
begin
  Result := '';
  Kept := False;
  repeat
    P := Pos(';', Value);
    More := P <> 0;
    if not More then P := Length(Value) + 1;
    Part := Copy(Value, 1, P - 1);
    Delete(Value, 1, P);
    if CompareText(Trim(Part), Entry) <> 0 then begin
      if Kept then Result := Result + ';';
      Result := Result + Part;
      Kept := True;
    end;
  until not More;
end;
procedure CurStepChanged(CurStep: TSetupStep);
var Value, Entry: String;
begin
  if CurStep = ssPostInstall then begin
    Entry := ExpandConstant('{app}');
    RegQueryStringValue(HKCU, 'Environment', 'Path', Value);
    if not HasEntry(Value, Entry) then begin
      if not RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Entry + ';' + Value) then
        RaiseException('Could not add the command to your PATH.');
      RegWriteStringValue(HKCU, StateKey, 'AddedPath', Entry);
    end;
  end;
end;
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var Value, Entry: String;
begin
  if CurUninstallStep = usPostUninstall then begin
    if RegQueryStringValue(HKCU, StateKey, 'AddedPath', Entry) then begin
      RegQueryStringValue(HKCU, 'Environment', 'Path', Value);
      RegWriteExpandStringValue(HKCU, 'Environment', 'Path', WithoutEntry(Value, Entry));
      RegDeleteValue(HKCU, StateKey, 'AddedPath');
    end;
  end;
end;
