function CopyExampleOverlay(Name: String; ReplaceExisting: Boolean): Integer;
var
  ProgramPath, Params: String;
  ExitCode: Integer;
begin
  ProgramPath := ExpandConstant('{app}\gremlinEx.exe');
  Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
    ExpandConstant('{app}\overlay-settings.ps1') + '" -Program "' +
    ProgramPath + '" -ExampleName "' + Name + '"';
  if ReplaceExisting then Params := Params + ' -ReplaceExisting';
  if ExecAsOriginalUser(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    Params, '', SW_HIDE, ewWaitUntilTerminated, ExitCode) then
    Result := ExitCode
  else
    Result := 1;
end;

procedure InstallExampleOverlay(Name: String);
var
  Outcome: Integer;
  Failure: String;
begin
  Outcome := CopyExampleOverlay(Name, False);
  if Outcome = 2 then begin
    if not WizardSilent then begin
      if SuppressibleMsgBox('Your GremlinEx profile folder already contains "' + Name + '".' + #13#10#13#10 +
        'Replace it with the version included in this installer?',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
        Outcome := CopyExampleOverlay(Name, True);
    end;
    if Outcome = 2 then
      Log('Kept the existing demo overlay: ' + Name);
  end;
  if (Outcome <> 0) and (Outcome <> 2) then begin
    Failure := 'Setup could not copy "' + Name + '" to your GremlinEx profile folder.';
    Log(Failure);
    SuppressibleMsgBox(Failure + #13#10 +
      'You can import it from _internal\examples in the installation folder.', mbError, MB_OK, IDOK);
  end
  else if not DeleteFile(ExpandConstant('{app}\_internal\examples\') + Name) then begin
    Log('Unable to remove the staged demo overlay: ' + Name);
  end;
end;

procedure InstallExampleOverlays;
var
  Example: TFindRec;
begin
  { Older releases selected in online setup may not contain demos. }
  if FindFirst(ExpandConstant('{app}\_internal\examples\*.gexoverlay'), Example) then begin
    try
      repeat
        if (Example.Attributes and FILE_ATTRIBUTE_DIRECTORY) = 0 then
          InstallExampleOverlay(Example.Name);
      until not FindNext(Example);
    finally
      FindClose(Example);
    end;
    { Remove the staging directory if all demos were handled and no other files remain. }
    RemoveDir(ExpandConstant('{app}\_internal\examples'));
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
