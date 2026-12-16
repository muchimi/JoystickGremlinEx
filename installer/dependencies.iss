// Shared by the bundled and online installers. Require a live driver response;
// neither registry data nor the presence of the packaged DLL proves installation.
var
  DependencyRestartRequired: Boolean;
  BridgeStatusChecked, BridgeInstalled, BridgeCanInstall, VjoyInstalled: Boolean;
  BridgeInstalledVersion, BridgeLatestVersion, BridgeAction: String;
  BridgeConnectionState, BridgeConnectionMessage: String;
  BridgeCheckProgress: TOutputProgressWizardPage;
  BridgeConnectionLabel: TNewStaticText;
  BridgeTestButton: TNewButton;

function IsVjoyInstalled(): Boolean; forward;

function VJoyDriverEnabled: Boolean;
external 'vJoyEnabled@files:vJoyInterface.dll cdecl delayload setuponly';

function VJoyDeviceStatus(DeviceID: Cardinal): Integer;
external 'GetVJDStatus@files:vJoyInterface.dll cdecl delayload setuponly';

function NeedsHidHide: Boolean;
var
  Version: String;
begin
  Result := not (
    RegKeyExists(HKLM, 'SYSTEM\CurrentControlSet\Services\HidHide') or
    RegQueryStringValue(HKCR64, 'Installer\Dependencies\NSS.Drivers.HidHide.x64', 'Version', Version) or
    RegQueryStringValue(HKCR32, 'Installer\Dependencies\NSS.Drivers.HidHide.x64', 'Version', Version));
end;

function IsMaestroBridgeInstalled: Boolean;
begin
  Result := (
    RegKeyExists(HKLM, 'SYSTEM\CurrentControlSet\Services\GEXMaestroBridgeService') or
    RegKeyExists(HKLM64, 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{D26DA10A-73A7-482A-A711-6B7E04C8D8A0}_is1') or
    RegKeyExists(HKLM32, 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{D26DA10A-73A7-482A-A711-6B7E04C8D8A0}_is1') or
    FileExists(ExpandConstant('{autopf}\GEXMaestroBridge\GEXMaestroBridgeService.exe')) or
    FileExists(ExpandConstant('{sd}\GremlinEx\GEXMaestroBridge\GEXMaestroBridgeService.exe')));
end;

procedure CheckMaestroBridgeStatus(ConnectionOnly: Boolean);
var
  StatusFile, Params: String;
  ExitCode: Integer;
begin
  if BridgeStatusChecked and not ConnectionOnly then exit;
  BridgeStatusChecked := True;
  BridgeConnectionState := 'not_tested';
  BridgeConnectionMessage := 'The localhost bridge connection could not be checked. Check Tools > Maestro Devices after setup.';
  if not ConnectionOnly then begin
    BridgeInstalled := IsMaestroBridgeInstalled;
    VjoyInstalled := IsVjoyInstalled;
    BridgeCanInstall := not BridgeInstalled;
  end;
  // Keep a useful local status if PowerShell or the online version check fails.
  if BridgeInstalled then begin
    if not RegQueryStringValue(HKLM64,
      'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{D26DA10A-73A7-482A-A711-6B7E04C8D8A0}_is1',
      'DisplayVersion', BridgeInstalledVersion) then
      RegQueryStringValue(HKLM32,
        'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{D26DA10A-73A7-482A-A711-6B7E04C8D8A0}_is1',
        'DisplayVersion', BridgeInstalledVersion);
  end;
  ExtractTemporaryFile('dependencies.ps1');
  StatusFile := ExpandConstant('{tmp}\maestro-bridge-status.ini');
  if FileExists(StatusFile) then DeleteFile(StatusFile);
  Params := '-NoProfile -ExecutionPolicy Bypass -File "' +
    ExpandConstant('{tmp}\dependencies.ps1') + '" -Component bridge -CheckOnly -StatusFile "' + StatusFile + '"';
  if ConnectionOnly then Params := Params + ' -ConnectionOnly';
  if BridgeCheckProgress = nil then
    BridgeCheckProgress := CreateOutputProgressPage('Optional components', 'Checking GEX Maestro Bridge');
  if not WizardSilent then begin
    if ConnectionOnly then
      BridgeCheckProgress.SetText('Testing the bridge OSC connection on localhost...', '')
    else
      BridgeCheckProgress.SetText('Checking the installed bridge and published updates...', '');
    BridgeCheckProgress.Show;
  end;
  try
    if Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      Params, '', SW_HIDE, ewWaitUntilTerminated, ExitCode) and (ExitCode = 0) and FileExists(StatusFile) then begin
      BridgeInstalled := GetIniString('Bridge', 'Installed', '0', StatusFile) = '1';
      BridgeInstalledVersion := GetIniString('Bridge', 'InstalledVersion', '', StatusFile);
      if not ConnectionOnly then begin
        BridgeLatestVersion := GetIniString('Bridge', 'LatestVersion', '', StatusFile);
        BridgeAction := GetIniString('Bridge', 'Action', 'none', StatusFile);
        BridgeCanInstall := (BridgeAction = 'install') or (BridgeAction = 'upgrade');
      end;
      BridgeConnectionState := GetIniString('Bridge', 'ConnectionState', 'not_tested', StatusFile);
      BridgeConnectionMessage := GetIniString('Bridge', 'ConnectionMessage', 'The localhost bridge connection was not tested.', StatusFile);
    end else
      Log('Unable to check the installed Maestro Bridge version; an unconfirmed upgrade will not be offered.');
  finally
    if not WizardSilent then BridgeCheckProgress.Hide;
  end;
  Log('Maestro Bridge connection: ' + BridgeConnectionState + ': ' + BridgeConnectionMessage);
  if BridgeConnectionLabel <> nil then BridgeConnectionLabel.Caption := BridgeConnectionMessage;
end;

function ShowMaestroBridge: Boolean;
begin
  CheckMaestroBridgeStatus(False);
  // Keep the installed-version note visible even when no component needs installing.
  Result := BridgeInstalled or BridgeCanInstall;
end;

function NeedsMaestroBridge: Boolean;
begin
  CheckMaestroBridgeStatus(False);
  Result := BridgeCanInstall;
end;

function MaestroBridgeDescription(Param: String): String;
begin
  CheckMaestroBridgeStatus(False);
  if not BridgeInstalled then begin
    Result := 'Install GEX Maestro Bridge for HIDMaestro virtual controllers';
    if BridgeLatestVersion <> '' then Result := Result + ' (' + BridgeLatestVersion + ')';
  end else if BridgeCanInstall then
    Result := 'Upgrade GEX Maestro Bridge from ' + BridgeInstalledVersion + ' to ' + BridgeLatestVersion
  else if BridgeInstalledVersion = '' then
    Result := 'GEX Maestro Bridge is already installed (version unavailable; upgrade not offered)'
  else if BridgeLatestVersion = '' then
    Result := 'GEX Maestro Bridge ' + BridgeInstalledVersion + ' is already installed (update check unavailable)'
  else if BridgeAction = 'path_unavailable' then
    Result := 'GEX Maestro Bridge ' + BridgeLatestVersion + ' is available (installed executable could not be located)'
  else
    Result := 'GEX Maestro Bridge ' + BridgeInstalledVersion + ' is already installed (latest: ' + BridgeLatestVersion + '; no upgrade needed)';
end;

<event('CurPageChanged')>
procedure UpdateDependencyChoices(CurPageID: Integer);
var
  I: Integer;
begin
  if CurPageID <> wpSelectTasks then exit;
  if VjoyInstalled then
    BridgeConnectionLabel.Caption := 'Warning: vJoy is running with configured devices.' + #13#10 +
      'This does not prevent installing GEX Maestro Bridge.' + #13#10 +
      'Any remaining vJoy installation may be disabled and configuration data deleted when the bridge is running due to a known driver level conflict.'
  else
    BridgeConnectionLabel.Caption := BridgeConnectionMessage;
  BridgeTestButton.Enabled := BridgeInstalled;
  for I := 0 to WizardForm.TasksList.Items.Count - 1 do begin
    if WizardForm.TasksList.Items[I] = MaestroBridgeDescription('') then begin
      if not BridgeCanInstall then WizardForm.TasksList.Checked[I] := False;
      WizardForm.TasksList.ItemEnabled[I] := BridgeCanInstall;
    end;
  end;
end;

procedure NotifyBridgeConnection;
begin
  if BridgeConnectionState = 'connected' then
    SuppressibleMsgBox(BridgeConnectionMessage, mbInformation, MB_OK, IDOK)
  else
    SuppressibleMsgBox(BridgeConnectionMessage, mbError, MB_OK, IDOK);
end;

procedure RetestBridgeConnection(Sender: TObject);
begin
  CheckMaestroBridgeStatus(True);
  NotifyBridgeConnection;
end;

procedure InitializeDependencies;
begin
  WizardForm.SelectTasksLabel.Caption :=
    'Select optional components to install or upgrade after GremlinEx is installed. ' +
    'Driver installation may require a restart.';
  BridgeConnectionLabel := TNewStaticText.Create(WizardForm);
  BridgeConnectionLabel.Parent := WizardForm.SelectTasksPage;
  BridgeConnectionLabel.AutoSize := False;
  BridgeConnectionLabel.WordWrap := True;
  BridgeConnectionLabel.ShowAccelChar := False;
  BridgeConnectionLabel.SetBounds(WizardForm.TasksList.Left,
    WizardForm.TasksList.Top + WizardForm.TasksList.Height - ScaleY(88),
    WizardForm.TasksList.Width, ScaleY(54));
  WizardForm.TasksList.Height := WizardForm.TasksList.Height - ScaleY(96);
  BridgeTestButton := TNewButton.Create(WizardForm);
  BridgeTestButton.Parent := WizardForm.SelectTasksPage;
  BridgeTestButton.SetBounds(BridgeConnectionLabel.Left, BridgeConnectionLabel.Top + ScaleY(58), ScaleX(160), ScaleY(25));
  BridgeTestButton.Caption := 'Test localhost bridge';
  BridgeTestButton.OnClick := @RetestBridgeConnection;
end;

procedure InstallDependency(Component, DisplayName: String);
var
  Params, ErrorText: String;
  ExitCode: Integer;
begin
  ExtractTemporaryFile('dependencies.ps1');
  Params := '-NoProfile -ExecutionPolicy Bypass -File "' +
    ExpandConstant('{tmp}\dependencies.ps1') + '" -Component ' + Component;
  if WizardSilent then Params := Params + ' -Silent';
  if (Component = 'bridge') and WizardIsTaskSelected('gexrail') then
    Params := Params + ' -InstallRail';
  Log('Running optional installer: ' + DisplayName);
  WizardForm.StatusLabel.Caption := 'Installing optional dependency: ' + DisplayName;
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    Params, '', SW_SHOW, ewWaitUntilTerminated, ExitCode) then
    ErrorText := 'could not be started'
  else if (ExitCode = 3010) or (ExitCode = 1641) then begin
    DependencyRestartRequired := True;
    if Component = 'bridge' then
      SuppressibleMsgBox('GEX Maestro Bridge requires a Windows restart before its connection can be tested.', mbInformation, MB_OK, IDOK);
    exit;
  end else if ExitCode = 0 then begin
    if Component = 'bridge' then begin
      CheckMaestroBridgeStatus(True);
      NotifyBridgeConnection;
    end;
    exit;
  end
  else if (Component = 'bridge') and (ExitCode = 11) then begin
    SuppressibleMsgBox('Maestro Bridge was installed or is current, but gex-rail setup failed. ' +
      'Rerun Bridge Setup with the gex-rail task selected or check the Windows Application event log.',
      mbError, MB_OK, IDOK);
    exit;
  end
  else if (Component = 'bridge') and (ExitCode = 10001) then begin
    ErrorText := 'The automatic GEX Maestro Bridge upgrade failed. Uninstall the old bridge manually before trying again.' + #13#10 + #13#10 +
      '1. Close GremlinEx and any open GEX Maestro Bridge console window.' + #13#10 +
      '2. Open Windows Settings > Apps > Installed apps (Apps & features on Windows 10).' + #13#10 +
      '3. Find GEX Maestro Bridge, choose Uninstall, and follow the prompts.' + #13#10 +
      '4. When the uninstall finishes, restart Windows if prompted. Then rerun GremlinEx Setup and select GEX Maestro Bridge under Optional dependencies.';
    Log(ErrorText);
    SuppressibleMsgBox(ErrorText, mbError, MB_OK, IDOK);
    exit;
  end
  else if ExitCode = 1602 then ErrorText := 'was cancelled'
  else ErrorText := 'failed (exit code ' + IntToStr(ExitCode) + ')';
  Log(DisplayName + ' ' + ErrorText);
  SuppressibleMsgBox('GremlinEx was installed, but the optional ' + DisplayName +
    ' installer ' + ErrorText + '. You can install it separately later. ' +
    'For download errors, check the connection and the project''s published releases.',
    mbInformation, MB_OK, IDOK);
end;

procedure RegisterMaestroHidClient;
var Params: String; ResultCode: Integer;
begin
  ExtractTemporaryFile('dependencies.ps1');
  Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
    ExpandConstant('{tmp}\dependencies.ps1') + '" -Component bridge -RegisterHidClient "' +
    ExpandConstant('{app}\gremlinEx.exe') + '"';
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) or (ResultCode <> 0) then
    Log('Unable to register GremlinEx for the local Maestro keyboard and mouse pipe.');
end;

procedure InstallQueuedDependencies;
begin
  // Run sequentially, before the [Run] entry can launch GremlinEx.
  if WizardIsTaskSelected('hidhide') and NeedsHidHide then
    InstallDependency('hidhide', 'HidHide');
  if WizardIsTaskSelected('gexrail') or (WizardIsTaskSelected('maestrobridge') and NeedsMaestroBridge) then
    InstallDependency('bridge', 'GEX Maestro Bridge');
end;

function NeedRestart: Boolean;
begin
  Result := DependencyRestartRequired;
end;

function IsVjoyInstalled(): Boolean;
// Require a live DLL response and at least one defined device. Registry data is a hint.
var
  Name, RegValVjoy, Path: String;
  Len: Longint;
  DeviceID, Status: Integer;
  Res, DriverResponding: Boolean;
  Names: TArrayOfString;
begin
  Result := RegKeyExists(HKEY_LOCAL_MACHINE, 'SYSTEM\CurrentControlSet\Services\vjoy');
  RegValVjoy := 'SYSTEM\CurrentControlSet\Enum\Root\HIDCLASS';

  // Enumerate the subkeys (typically '0000', '0001', etc.)
  if not Result and RegGetSubkeyNames(HKEY_LOCAL_MACHINE, RegValVjoy, Names) then
    if GetArrayLength(Names) > 0 then begin
    // Check the first device instance registered under HIDCLASS
    RegValVjoy := RegValVjoy + '\' + Names[0];
    Name := 'Service';

    // Look up the name of the driver service handling this device
    Res := RegQueryStringValue(HKEY_LOCAL_MACHINE, RegValVjoy, Name, Path);
    if Res then
      Len := Length(Path)
    else
      Len := 0;

    if (Len > 0) and (CompareText(Path, 'vjoy') = 0) then
      Result := True;
  end;

  // Checks both 32-bit and 64-bit views of the Windows Uninstall Registry
  if not Result then
  begin
    Result := RegKeyExists(HKEY_LOCAL_MACHINE, 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{8E31F76F-74C3-47F1-9550-E041EEDC5FBB}_is1') or
              RegKeyExists(HKEY_LOCAL_MACHINE, 'SOFTWARE\Wow6432Node\Microsoft\Windows\CurrentVersion\Uninstall\{8E31F76F-74C3-47F1-9550-E041EEDC5FBB}_is1');
  end;
  try
    DriverResponding := VJoyDriverEnabled;
    if Result and not DriverResponding then
      Log('Ignoring stale vJoy registry data: the driver did not respond through the DLL.');
    Result := False;
    if DriverResponding then begin
      for DeviceID := 1 to 16 do begin
        Status := VJoyDeviceStatus(DeviceID);
        // Owned (0), free (1), or busy (2) means defined. Do not acquire it.
        if (Status >= 0) and (Status <= 2) then begin
          Result := True;
          Break;
        end;
      end;
      if not Result then
        Log('The vJoy driver responds through its DLL, but no device is defined in slots 1..16.');
    end;
  except
    Log('Unable to query the vJoy driver through its DLL: ' + GetExceptionMessage);
    Result := False;
  end;
end;
