// Inno Setup 6.4 renamed the Pascal Scripting copy function.
#if Ver >= EncodeVer(6, 4, 0)
  #define WasmCopyFile "CopyFile"
#else
  #define WasmCopyFile "FileCopy"
#endif

var
  WasmStage: String;
  WasmDetectionDone, WasmAvailable: Boolean;

procedure PrepareWasmStage;
var
  Helper, Stage: String;
begin
  if WasmStage <> '' then exit;
  // The original user may differ from the administrator who owns Setup's temp folder.
  Stage := ExpandConstant('{commonappdata}\GremlinEx-Wasm-') +
    ExtractFileName(ExpandConstant('{tmp}'));
  if not CreateDir(Stage) then
    RaiseException('Could not create the MSFS WASM installer staging directory.');
  WasmStage := Stage;
  Helper := 'msfs-wasm.ps1';
  ExtractTemporaryFile(Helper);
  if not {#WasmCopyFile}(ExpandConstant('{tmp}\') + Helper, AddBackslash(WasmStage) + Helper, True) then
    RaiseException('Could not stage the MSFS WASM installer helper.');
end;

function RunWasmHelper(Arguments: String; var ExitCode: Integer): Boolean;
begin
  Result := ExecAsOriginalUser(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
    AddBackslash(WasmStage) + 'msfs-wasm.ps1" ' + Arguments,
    '', SW_HIDE, ewWaitUntilTerminated, ExitCode);
end;

function ShowMsfsWasm: Boolean;
var
  ExitCode: Integer;
begin
  if not WasmDetectionDone then begin
    WasmDetectionDone := True;
    try
      PrepareWasmStage;
      WasmAvailable := RunWasmHelper('-Detect', ExitCode) and (ExitCode = 0);
      Log('MSFS Community detection returned ' + IntToStr(ExitCode) + '.');
    except
      Log('MSFS Community detection failed: ' + GetExceptionMessage);
    end;
  end;
  Result := WasmAvailable;
end;

procedure InstallMsfsWasm;
var
  ArchiveName, ArchivePath, ModuleName, ModulePath, Reason: String;
  ExitCode: Integer;
begin
  if not WizardIsTaskSelected('msfswasm') or not ShowMsfsWasm then exit;

  WizardForm.StatusLabel.Caption := 'Installing the GremlinEx WASM module into MSFS...';
  ArchiveName := 'msfs wasm module.zip';
  ArchivePath := AddBackslash(WasmStage) + ArchiveName;
  ModuleName := 'msfs-release.wasm';
  ModulePath := AddBackslash(WasmStage) + ModuleName;
  try
    ExtractTemporaryFile(ArchiveName);
    if not {#WasmCopyFile}(ExpandConstant('{tmp}\') + ArchiveName, ArchivePath, True) then
      RaiseException('Could not stage the MSFS WASM package.');
    ExtractTemporaryFile(ModuleName);
    if not {#WasmCopyFile}(ExpandConstant('{tmp}\') + ModuleName, ModulePath, True) then
      RaiseException('Could not stage the compiled MSFS WASM module.');
    if not RunWasmHelper('-PackageZip "' + ArchivePath + '" -WasmPath "' + ModulePath + '"', ExitCode) then
      Reason := 'Setup could not start the WASM installer.'
    else begin
      Log('MSFS WASM installation returned ' + IntToStr(ExitCode) + '.');
      if ExitCode = 0 then exit
      else if ExitCode = 2 then Reason := 'Setup could no longer find an MSFS Community folder.'
      else if ExitCode = 3 then Reason := 'Close Microsoft Flight Simulator before installing the module.'
      else Reason := 'Setup could not update every detected MSFS Community folder.';
    end;
  except
    Reason := GetExceptionMessage;
  end;
  Log('Optional MSFS WASM installation: ' + Reason);
  SuppressibleMsgBox('GremlinEx was installed. ' + Reason, mbInformation, MB_OK, IDOK);
end;

<event('DeinitializeSetup')>
procedure RemoveWasmStage;
begin
  if WasmStage = '' then exit;
  DeleteFile(AddBackslash(WasmStage) + 'msfs-wasm.ps1');
  DeleteFile(AddBackslash(WasmStage) + 'msfs wasm module.zip');
  DeleteFile(AddBackslash(WasmStage) + 'msfs-release.wasm');
  RemoveDir(WasmStage);
end;
