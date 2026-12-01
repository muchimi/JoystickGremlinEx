procedure InstallExampleOverlay;
var
  ProgramPath, Params, Failure: String;
  ExitCode: Integer;
begin
  { Older releases selected in online setup may not contain the example. }
  if not FileExists(ExpandConstant('{app}\_internal\examples\SC Ex Example.gexoverlay')) then
    exit;
  ProgramPath := ExpandConstant('{app}\gremlinEx.exe');
  Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
    ExpandConstant('{app}\overlay-settings.ps1') + '" -Program "' +
    ProgramPath + '" -InstallExample';
  if ExecAsOriginalUser(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    Params, '', SW_HIDE, ewWaitUntilTerminated, ExitCode) and (ExitCode = 0) then begin
    Log('Installed or preserved the SC Ex example overlay in the GremlinEx profile folder.');
  end
  else begin
    Failure := 'Setup could not copy the SC Ex example overlay to your GremlinEx profile folder.';
    Log(Failure);
    SuppressibleMsgBox(Failure + #13#10 +
      'You can import it from _internal\examples in the installation folder.', mbError, MB_OK, IDOK);
  end;
end;

procedure ConfigureOverlay;
var
  ProgramPath, PowerShellPath, Selection, Params, Failure: String;
  Port, ExitCode: Integer;
begin
  ProgramPath := ExpandConstant('{app}\gremlinEx.exe');
  PowerShellPath := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
  if WizardIsTaskSelected('overlayweb') then Selection := 'enabled'
  else Selection := 'disabled';
  Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
    ExpandConstant('{app}\overlay-settings.ps1') + '" -Program "' +
    ProgramPath + '" -Overlay ' + Selection;
  if not ExecAsOriginalUser(PowerShellPath, Params, '', SW_HIDE, ewWaitUntilTerminated, Port) or
    ((Selection = 'enabled') and ((Port < 1024) or (Port > 65534))) or
    ((Selection = 'disabled') and (Port <> 0)) then begin
    Failure := 'GremlinEx Setup could not save the overlay settings for your Windows account.';
  end
  else if Selection = 'enabled' then begin
    ExtractTemporaryFile('overlay-firewall.ps1');
    Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
      ExpandConstant('{tmp}\overlay-firewall.ps1') + '" -Program "' +
      ProgramPath + '" -Port ' + IntToStr(Port) + ' -AddIfMissing';
    if not Exec(PowerShellPath, Params, '', SW_HIDE, ewWaitUntilTerminated, ExitCode) then
      ExitCode := 1;
    if ExitCode = 0 then
      Log('Verified the GremlinEx Private-network HTTP rule for TCP port ' + IntToStr(Port) + '.')
    else begin
      Failure := 'GremlinEx Setup could not enable local-network HTTP access on TCP port ' + IntToStr(Port) + '.';
      if ExitCode = 3 then Failure := Failure + ' Windows Firewall blocks this traffic.'
      else if ExitCode = 4 then Failure := Failure + ' Windows Firewall policy prevents a local rule.';
    end;
  end;
  if Failure <> '' then begin
    Log(Failure);
    SuppressibleMsgBox(Failure + #13#10 +
      'Review Options > Overlay in GremlinEx after setup.', mbError, MB_OK, IDOK);
  end;
end;
