param(
    [Parameter(Mandatory)][ValidateSet('hidhide', 'bridge')][string]$Component,
    [switch]$Silent,
    [switch]$InstallRail,
    [switch]$CheckOnly,
    [switch]$ConnectionOnly,
    [string]$StatusFile,
    [string]$RegisterHidClient
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Test-RegistryKey {
    param([Microsoft.Win32.RegistryHive]$Hive, [string]$Path)
    foreach ($view in @([Microsoft.Win32.RegistryView]::Registry64, [Microsoft.Win32.RegistryView]::Registry32)) {
        $root = [Microsoft.Win32.RegistryKey]::OpenBaseKey($Hive, $view)
        try {
            $key = $root.OpenSubKey($Path)
            if ($null -ne $key) {
                $key.Dispose()
                return $true
            }
        } finally { $root.Dispose() }
    }
    return $false
}

function Test-DependencyNeeded {
    param([string]$Name, [version]$AvailableVersion, $Installation)
    if ($Name -eq 'hidhide') {
        return -not ((Test-RegistryKey LocalMachine 'SYSTEM\CurrentControlSet\Services\HidHide') -or
            (Test-RegistryKey ClassesRoot 'Installer\Dependencies\NSS.Drivers.HidHide.x64'))
    }
    if ($null -eq $Installation) { $Installation = Get-BridgeInstallation }
    if ($Installation.Installed) {
        return ($Installation.Path -and $null -ne $Installation.Version -and
            $null -ne $AvailableVersion -and $AvailableVersion -gt $Installation.Version)
    }
    return $true
}

function Get-RegistryValue {
    param([string]$Path, [string]$Name)
    foreach ($view in @([Microsoft.Win32.RegistryView]::Registry64, [Microsoft.Win32.RegistryView]::Registry32)) {
        $root = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine, $view)
        try {
            $key = $root.OpenSubKey($Path)
            if ($null -ne $key) {
                try {
                    $value = $key.GetValue($Name)
                    if ($null -ne $value -and "$value" -ne '') { return [string]$value }
                } finally { $key.Dispose() }
            }
        } finally { $root.Dispose() }
    }
    return ''
}

function ConvertTo-BridgeVersion {
    param([string]$Value)
    # Normalize a missing .NET revision to zero; informational versions may add a commit hash.
    if ($Value -match '^\s*v?(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?(?:\+[0-9A-Za-z.-]+)?\s*$') {
        $revision = if ($Matches[4]) { $Matches[4] } else { '0' }
        $parsed = $null
        if ([version]::TryParse("$($Matches[1]).$($Matches[2]).$($Matches[3]).$revision", [ref]$parsed)) {
            return $parsed
        }
    }
    return $null
}

function Get-BridgeExecutableVersion {
    param([string]$Path)
    $info = [Diagnostics.FileVersionInfo]::GetVersionInfo($Path)
    $version = ConvertTo-BridgeVersion $info.ProductVersion
    if ($null -eq $version) { $version = ConvertTo-BridgeVersion $info.FileVersion }
    return $version
}

function Get-BridgeInstallation {
    $serviceKey = 'SYSTEM\CurrentControlSet\Services\GEXMaestroBridgeService'
    $uninstallKey = 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{D26DA10A-73A7-482A-A711-6B7E04C8D8A0}_is1'
    $installed = (Test-RegistryKey LocalMachine $serviceKey) -or (Test-RegistryKey LocalMachine $uninstallKey)
    $candidates = @()
    $existingPath = ''
    $imagePath = Get-RegistryValue $serviceKey 'ImagePath'
    if ($imagePath -match '^\s*"([^"]+\.exe)"' -or $imagePath -match '^\s*(.+?\.exe)(?:\s|$)') {
        $candidates += [Environment]::ExpandEnvironmentVariables($Matches[1])
    }
    $location = Get-RegistryValue $uninstallKey 'InstallLocation'
    if ($location) { $candidates += Join-Path $location 'GEXMaestroBridgeService.exe' }
    $candidates += Join-Path $env:SystemDrive 'GremlinEx\GEXMaestroBridge\GEXMaestroBridgeService.exe'
    foreach ($programFilesPath in @($env:ProgramW6432, $env:ProgramFiles)) {
        if ($programFilesPath) { $candidates += Join-Path $programFilesPath 'GEXMaestroBridge\GEXMaestroBridgeService.exe' }
    }
    foreach ($path in ($candidates | Select-Object -Unique)) {
        if (Test-Path -LiteralPath $path) {
            $installed = $true
            if (-not $existingPath) { $existingPath = $path }
            try { $version = Get-BridgeExecutableVersion $path } catch { $version = $null }
            if ($null -ne $version) { return [pscustomobject]@{Installed = $true; Version = $version; Path = $path; CommandLine = $imagePath} }
        }
    }
    $version = if ($installed) { ConvertTo-BridgeVersion (Get-RegistryValue $uninstallKey 'DisplayVersion') } else { $null }
    return [pscustomobject]@{Installed = [bool]$installed; Version = $version; Path = $existingPath; CommandLine = $imagePath}
}

function Get-BridgeEnvironmentValue {
    param([string]$Name)
    return [Environment]::GetEnvironmentVariable("MAESTRO_Osc__$Name", [EnvironmentVariableTarget]::Machine)
}

function ConvertFrom-BridgeSettingsJson {
    param([string]$Json)
    # The bridge's .NET configuration reader accepts comments and trailing commas,
    # but Windows PowerShell 5.1's ConvertFrom-Json rejects them. Preserve strings
    # as complete tokens so paths, URLs and escaped quotes are left unchanged.
    $stringToken = '"(?:[^"\\]|\\.)*"'
    $withoutComments = [regex]::Replace($Json, $stringToken + '|//[^\r\n]*|/\*[\s\S]*?\*/', {
        param($match)
        if ($match.Value.StartsWith('"')) { return $match.Value }
        return [regex]::Replace($match.Value, '[^\r\n]', ' ')
    })
    $normalized = [regex]::Replace($withoutComments, $stringToken + '|,(?=\s*[}\]])', {
        param($match)
        if ($match.Value -eq ',') {
            $previous = $match.Index - 1
            while ($previous -ge 0 -and [char]::IsWhiteSpace($withoutComments[$previous])) { $previous-- }
            if ($previous -lt 0 -or '{[:,'.Contains([string]$withoutComments[$previous])) {
                throw 'Invalid trailing comma: a JSON value is missing.'
            }
            return ''
        }
        return $match.Value
    })
    return ConvertFrom-Json -InputObject $normalized
}

function Get-BridgeProbeSettings {
    param($Installation)
    # Setup tests only localhost. Remote bridge addresses are configured in GEX after setup.
    $settings = [pscustomobject]@{Address = '127.0.0.1'; ReceivePort = 8010; SendPort = 8011}
    if ($Installation.Path) {
        $configPath = Join-Path (Split-Path -Parent $Installation.Path) 'appsettings.json'
        if (Test-Path -LiteralPath $configPath) {
            try {
                $osc = (ConvertFrom-BridgeSettingsJson (Get-Content -LiteralPath $configPath -Raw)).Osc
            } catch {
                throw "Cannot read bridge UDP ports from '$configPath'. Check the file's JSON syntax and read permissions."
            }
            if ($null -ne $osc) {
                if ($null -ne $osc.ReceivePort) { $settings.ReceivePort = [int]$osc.ReceivePort }
                if ($null -ne $osc.SendPort) { $settings.SendPort = [int]$osc.SendPort }
                elseif ($null -ne $osc.ReceivePort) { $settings.SendPort = $settings.ReceivePort + 1 }
            }
        }
    }
    # Machine environment overrides apply to the installed Windows service.
    foreach ($name in @('ReceivePort', 'SendPort')) {
        $value = Get-BridgeEnvironmentValue $name
        if ($null -ne $value) {
            $settings.$name = [int]$value
            if ($name -eq 'ReceivePort') { $settings.SendPort = $settings.ReceivePort + 1 }
        }
    }
    # Port switches override JSON. A receive-only override selects receive + 1.
    $arguments = ''
    if ($Installation.CommandLine -match '^\s*(?:"[^"]+\.exe"|.+?\.exe)(.*)$') { $arguments = $Matches[1].Trim() }
    $receiveOverride = $null
    $sendOverride = $null
    $tokens = @([regex]::Matches($arguments, '"([^"]*)"|(\S+)') | ForEach-Object {
        if ($_.Groups[1].Success) { $_.Groups[1].Value } else { $_.Groups[2].Value }
    })
    for ($index = 0; $index -lt $tokens.Count; $index++) {
        $token = $tokens[$index]
        if ($token -match '^\d+$') {
            if ($null -eq $receiveOverride) { $receiveOverride = [int]$token } else { $sendOverride = [int]$token }
        } elseif ($token -match '^(?:--?|/)(port|receive-port|udp-port|Osc:ReceivePort|output-port|send-port|Osc:SendPort)(?:=(.*))?$') {
            $key = $Matches[1]
            $value = if ($token.Contains('=')) { $Matches[2] } elseif (++$index -lt $tokens.Count) { $tokens[$index] } else { throw "Missing value for $token" }
            $value = $value.Trim('"')
            switch -Regex ($key) {
                '^(port|receive-port|udp-port|Osc:ReceivePort)$' { $receiveOverride = [int]$value; break }
                '^(output-port|send-port|Osc:SendPort)$' { $sendOverride = [int]$value; break }
            }
        } elseif ($token -match '^(?:--?|/)[^=]+$' -and $token -notmatch '^(?:--?|/)mock$' -and $index + 1 -lt $tokens.Count) {
            # Skip unrelated configuration values, which might themselves be numeric.
            $index++
        }
    }
    if ($null -ne $receiveOverride) {
        $settings.ReceivePort = $receiveOverride
        $settings.SendPort = $receiveOverride + 1
    }
    if ($null -ne $sendOverride) { $settings.SendPort = $sendOverride }
    if ($Installation.CommandLine -and -not $arguments) {
        # Current bridge startup explicitly selects 8010/8011 when started without arguments.
        $settings.ReceivePort = 8010
        $settings.SendPort = 8011
    }
    if ($settings.ReceivePort -lt 1 -or $settings.ReceivePort -gt 65535 -or
        $settings.SendPort -lt 1 -or $settings.SendPort -gt 65535 -or $settings.ReceivePort -eq $settings.SendPort) {
        throw 'The bridge receive and reply ports must be different and between 1 and 65535.'
    }
    return $settings
}

function New-BridgeOscPacket {
    param([int]$RequestId, [switch]$Pong, [string]$ServiceVersion)
    $stream = New-Object IO.MemoryStream
    try {
        $versioned = $Pong -and $PSBoundParameters.ContainsKey('ServiceVersion')
        $strings = if ($versioned) { @('/maestro_pong', ',isis') }
                   elseif ($Pong) { @('/maestro_pong', ',isi') }
                   else { @('/maestro_ping', ',i') }
        foreach ($value in $strings) {
            $bytes = [Text.Encoding]::UTF8.GetBytes($value)
            $stream.Write($bytes, 0, $bytes.Length)
            do { $stream.WriteByte(0) } while ($stream.Length % 4 -ne 0)
        }
        $bytes = [BitConverter]::GetBytes($RequestId)
        if ([BitConverter]::IsLittleEndian) { [Array]::Reverse($bytes) }
        $stream.Write($bytes, 0, 4)
        if ($Pong) {
            $bytes = [Text.Encoding]::UTF8.GetBytes('MaestroOscService')
            $stream.Write($bytes, 0, $bytes.Length)
            do { $stream.WriteByte(0) } while ($stream.Length % 4 -ne 0)
            $stream.Write([byte[]]@(0, 0, 0, 1), 0, 4)
            if ($versioned) {
                $bytes = [Text.Encoding]::UTF8.GetBytes($ServiceVersion)
                $stream.Write($bytes, 0, $bytes.Length)
                do { $stream.WriteByte(0) } while ($stream.Length % 4 -ne 0)
            }
        }
        return ,$stream.ToArray()
    } finally { $stream.Dispose() }
}

function Test-BridgeOscPing {
    param([int]$ReceivePort = 8010, [int]$SendPort = 8011,
          [int]$TimeoutMilliseconds = 2000)
    $Address = '127.0.0.1'
    $receiver = $sender = $null
    try {
        $receiver = New-Object Net.Sockets.UdpClient([Net.Sockets.AddressFamily]::InterNetwork)
        $receiver.ExclusiveAddressUse = $true
        try { $receiver.Client.Bind((New-Object Net.IPEndPoint([Net.IPAddress]::Loopback, $SendPort))) }
        catch {
            return [pscustomobject]@{State = 'port_unavailable'; Message = "Cannot test the bridge: reply UDP port $SendPort is unavailable. Close GEX or other clients and retry."}
        }
        $requestId = Get-Random -Minimum 1 -Maximum 2147483647
        $packet = New-BridgeOscPacket $requestId
        $expected = [Convert]::ToBase64String((New-BridgeOscPacket $requestId -Pong))
        $versionOffset = (New-BridgeOscPacket $requestId -Pong -ServiceVersion '').Length - 4
        $utf8 = New-Object Text.UTF8Encoding($false, $true)
        $sender = New-Object Net.Sockets.UdpClient([Net.Sockets.AddressFamily]::InterNetwork)
        [void]$sender.Send($packet, $packet.Length, $Address, $ReceivePort)
        $timer = [Diagnostics.Stopwatch]::StartNew()
        $invalidPong = $false
        while ($timer.ElapsedMilliseconds -lt $TimeoutMilliseconds) {
            $receiver.Client.ReceiveTimeout = [Math]::Max(1, $TimeoutMilliseconds - [int]$timer.ElapsedMilliseconds)
            $remote = New-Object Net.IPEndPoint([Net.IPAddress]::Any, 0)
            try { $reply = $receiver.Receive([ref]$remote) } catch { break }
            if ($remote.Address.ToString() -ne $Address) { continue }
            $validPong = [Convert]::ToBase64String($reply) -ceq $expected
            if (-not $validPong -and $reply.Length -ge $versionOffset + 4) {
                $versionEnd = [Array]::IndexOf($reply, [byte]0, $versionOffset)
                if ($versionEnd -ge $versionOffset) {
                    try {
                        $version = $utf8.GetString($reply, $versionOffset, $versionEnd - $versionOffset)
                        $versionedPong = New-BridgeOscPacket $requestId -Pong -ServiceVersion $version
                        $validPong = [Convert]::ToBase64String($reply) -ceq [Convert]::ToBase64String($versionedPong)
                    } catch { }
                }
            }
            if ($validPong) {
                return [pscustomobject]@{State = 'connected'; Message = "Connected to GEX Maestro Bridge on localhost (${Address}:$ReceivePort; OSC protocol 1; reply UDP $SendPort)."}
            }
            if ([Text.Encoding]::ASCII.GetString($reply).StartsWith("/maestro_pong`0")) { $invalidPong = $true }
        }
        $message = if ($invalidPong) { 'The reply did not match the ping request, service name or OSC protocol 1.' }
                   else { 'No OSC ping reply from localhost. Check that the bridge is running locally and listening on these UDP ports. Configure remote bridges in GEX after setup.' }
        return [pscustomobject]@{State = 'failed'; Message = "Localhost bridge connection to ${Address}:$ReceivePort failed: $message"}
    } catch {
        return [pscustomobject]@{State = 'failed'; Message = "Localhost bridge connection test failed: $($_.Exception.GetBaseException().Message)"}
    } finally {
        if ($null -ne $sender) { $sender.Close() }
        if ($null -ne $receiver) { $receiver.Close() }
    }
}

function Test-BridgeConnection {
    param($Installation)
    if (-not $Installation.Installed) {
        return [pscustomobject]@{State = 'not_installed'; Message = 'No local GEX Maestro Bridge installation was detected; localhost connectivity has not been tested.'}
    }
    try {
        $settings = Get-BridgeProbeSettings $Installation
        return Test-BridgeOscPing -ReceivePort $settings.ReceivePort -SendPort $settings.SendPort
    } catch {
        return [pscustomobject]@{State = 'not_tested'; Message = "Localhost bridge connection could not be tested: $($_.Exception.Message)"}
    }
}

function Get-DependencyRelease {
    param([string]$Name)
    if ($Name -eq 'hidhide') {
        $repository = 'nefarius/HidHide'
        $pattern = '^HidHide_[0-9.]+_x64\.exe$'
    } else {
        $repository = 'muchimi/GEXMaestroBridgeService'
        $pattern = '^GEXMaestroBridgeSetup-[0-9.]+-x64\.exe$'
    }
    $headers = @{'User-Agent' = 'GremlinEx-Installer'; 'Accept' = 'application/vnd.github+json'}
    $release = Invoke-RestMethod -Uri "https://api.github.com/repos/$repository/releases/latest" -Headers $headers -TimeoutSec 15
    if ($release.draft -or $release.prerelease) { throw 'A stable dependency release is required.' }
    $assets = @($release.assets | Where-Object { $_.name -cmatch $pattern })
    if ($assets.Count -ne 1) { throw "No unique x64 setup asset was found in $repository. Install it separately from the project's releases." }
    $asset = $assets[0]
    if (-not $asset.browser_download_url.StartsWith("https://github.com/$repository/releases/download/", [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Unexpected dependency download location.'
    }
    $version = $null
    if ($Name -eq 'bridge') {
        $version = ConvertTo-BridgeVersion ($asset.name -replace '^GEXMaestroBridgeSetup-|\-x64\.exe$', '')
        if ($null -eq $version) { throw 'The bridge release does not have a valid version.' }
    }
    return [pscustomobject]@{Asset = $asset; Headers = $headers; Version = $version}
}

function Get-BridgeUpdateStatus {
    param([switch]$CheckConnection, [switch]$SkipReleaseCheck)
    $installed = Get-BridgeInstallation
    $status = [pscustomobject]@{
        Installed = $installed.Installed; InstalledVersion = $installed.Version; Installation = $installed
        LatestVersion = $null; Action = 'none'; Release = $null; Error = ''
        ConnectionState = 'not_tested'; ConnectionMessage = 'The bridge connection was not tested.'
    }
    if ($CheckConnection) {
        $connection = Test-BridgeConnection $installed
        $status.ConnectionState = $connection.State
        $status.ConnectionMessage = $connection.Message
    }
    if ($SkipReleaseCheck) { return $status }
    if (-not $installed.Installed) {
        $status.Action = 'install'
    }
    try {
        $status.Release = Get-DependencyRelease 'bridge'
        $status.LatestVersion = $status.Release.Version
        if ($installed.Installed -and $null -ne $installed.Version -and $status.LatestVersion -gt $installed.Version) {
            $status.Action = if ($installed.Path) { 'upgrade' } else { 'path_unavailable' }
        }
    } catch { $status.Error = [string]$_ }
    return $status
}

function Write-BridgeUpdateStatus {
    param($Status, [string]$Path)
    $installedVersion = ''
    $latestVersion = ''
    if ($null -ne $Status.InstalledVersion) {
        $parts = if ($Status.InstalledVersion.Revision -eq 0) { 3 } else { 4 }
        $installedVersion = $Status.InstalledVersion.ToString($parts)
    }
    if ($null -ne $Status.LatestVersion) {
        $parts = if ($Status.LatestVersion.Revision -eq 0) { 3 } else { 4 }
        $latestVersion = $Status.LatestVersion.ToString($parts)
    }
    @('[Bridge]', "Installed=$([int]$Status.Installed)", "InstalledVersion=$installedVersion",
      "LatestVersion=$latestVersion", "Action=$($Status.Action)", "ConnectionState=$($Status.ConnectionState)",
      "ConnectionMessage=$($Status.ConnectionMessage -replace '[\r\n]+', ' ')") | Set-Content -LiteralPath $Path -Encoding Unicode
}

function Get-DependencyInstaller {
    param([string]$Name, [string]$Stage, $Release = $null)
    if ($null -eq $Release) { $Release = Get-DependencyRelease $Name }
    $asset = $Release.Asset
    $download = Join-Path $Stage 'dependency-setup.exe'
    Invoke-WebRequest -UseBasicParsing -Uri $asset.browser_download_url -Headers $Release.Headers -OutFile $download -TimeoutSec 600
    if ((Get-Item -LiteralPath $download).Length -lt 1024) { throw 'Dependency download is unexpectedly small.' }
    if ($asset.digest -match '^sha256:([a-fA-F0-9]{64})$') {
        if ((Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash -ine $Matches[1]) {
            throw 'Dependency download checksum mismatch.'
        }
    }
    return $download
}

function Invoke-DependencySetup {
    param([string]$Name, [string]$SetupPath, [bool]$Quiet, [string]$InstallDirectory, [bool]$RailSelected)
    if ($Name -eq 'hidhide') {
        $arguments = @('/norestart')
        if ($Quiet) { $arguments += '/quiet' }
    } else {
        $railTask = if ($RailSelected) { 'gexrail' } else { '!gexrail' }
        $arguments = @('/NORESTART', '/RESTARTEXITCODE=3010', "/MERGETASKS=$railTask")
        if ($InstallDirectory) {
            # Keep a drive-root path valid inside a quoted Windows command-line argument.
            if ($InstallDirectory.EndsWith('\')) { $InstallDirectory += '.' }
            $arguments += '/DIR="' + $InstallDirectory + '"'
        }
        if ($Quiet) { $arguments += @('/VERYSILENT', '/SUPPRESSMSGBOXES') }
    }
    $processOptions = @{FilePath = $SetupPath; ArgumentList = $arguments; Wait = $true; PassThru = $true}
    if ($Name -eq 'bridge') { $processOptions.Verb = 'RunAs' }
    if ($Quiet) { $processOptions.WindowStyle = 'Hidden' }
    $process = Start-Process @processOptions
    return $process.ExitCode
}

function Install-RailOnCurrentBridge {
    param($Installation)
    if (-not $Installation.Path -or $Installation.Version -lt [version]'0.1.9.0') {
        Write-Warning 'Installing gex-rail requires Maestro Bridge 0.1.9 or newer.'
        return 1
    }
    try {
        $directory = Split-Path -LiteralPath $Installation.Path
        $request = Join-Path $directory 'gex-rail.install'
        if (-not [IO.File]::Exists($request)) {
            [IO.File]::Open($request, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write).Dispose()
        }
        if ($Installation.CommandLine -match '^\s*"([^"]+\.exe)"|^\s*(.+?\.exe)(?:\s|$)') {
            $registeredExe = if ($Matches[1]) { $Matches[1] } else { $Matches[2] }
            $registeredExe = [Environment]::ExpandEnvironmentVariables($registeredExe)
            if ([IO.Path]::GetFullPath($registeredExe) -eq [IO.Path]::GetFullPath($Installation.Path)) {
                $service = Get-Service -Name 'GEXMaestroBridgeService' -ErrorAction SilentlyContinue
                if ($service -and $service.Status -eq 'Running') { Restart-Service -InputObject $service }
            }
        }
        return 0
    } catch {
        Write-Warning "gex-rail setup failed: $_"
        return 11
    }
}

function Invoke-DependencyInstall {
    param([string]$Name, [bool]$Quiet, [bool]$RailSelected)
    $stage = $null
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $release = $null
        $installDirectory = ''
        if ($Name -eq 'bridge') {
            $status = Get-BridgeUpdateStatus
            if ($RailSelected -and $status.Installation.Version -ge [version]'0.1.9.0' -and
                ($status.Error -or $status.Action -notin @('install', 'upgrade'))) {
                return Install-RailOnCurrentBridge $status.Installation
            }
            if ($status.Error) { throw $status.Error }
            if ($RailSelected -and ($status.Action -notin @('install', 'upgrade') -or
                $status.LatestVersion -lt [version]'0.1.9.0')) {
                throw 'Installing gex-rail requires an installed or available Maestro Bridge 0.1.9 or newer.'
            }
            if ($status.Action -notin @('install', 'upgrade')) {
                Write-Host 'Bridge installation or upgrade is not needed or could not be confirmed; skipping.'
                return 0
            }
            $release = $status.Release
            if ($status.Action -eq 'upgrade') {
                $installDirectory = Split-Path -LiteralPath $status.Installation.Path
            }
        }
        if ($Name -eq 'hidhide' -and -not (Test-DependencyNeeded $Name)) {
            Write-Host "$Name is already installed or no longer needed; skipping."
            return 0
        }
        $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
        $stage = Join-Path $tempRoot ('gremlinex-dependency-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $stage | Out-Null
        $InstallerPath = Get-DependencyInstaller $Name $stage $release
        # Confirm the version and original installation are still the intended target.
        $current = if ($Name -eq 'bridge') { Get-BridgeInstallation }
        if (($Name -eq 'bridge' -and ($current.Installed -ne $status.Installed -or
            $current.Path -ne $status.Installation.Path)) -or -not (Test-DependencyNeeded $Name $release.Version $current)) {
            Write-Host "$Name was installed or upgraded while downloading; skipping the downloaded setup."
            if ($Name -eq 'bridge' -and $RailSelected) { return Install-RailOnCurrentBridge $current }
            return 0
        }
        $exitCode = Invoke-DependencySetup $Name $InstallerPath $Quiet $installDirectory $RailSelected
        if ($Name -eq 'bridge') {
            # Inno Setup reports user cancellation as 2 or 5.
            if ($exitCode -in 2, 5) {
                $exitCode = 1602
            } elseif ($status.Action -eq 'upgrade' -and $exitCode -notin 0, 11, 1602, 1641, 3010) {
                Write-Warning "The existing bridge could not be upgraded (bridge setup exit code $exitCode)."
                # Tell the parent installer to show the manual reinstall instructions.
                $exitCode = 10001
            }
        }
    } catch {
        Write-Warning "Optional $Name installation failed: $_"
        $exitCode = 1
    } finally {
        if ($stage) {
            $resolvedStage = [IO.Path]::GetFullPath($stage)
            if ([IO.Path]::GetDirectoryName($resolvedStage) -eq $tempRoot.TrimEnd('\') -and
                [IO.Path]::GetFileName($resolvedStage) -match '^gremlinex-dependency-[a-f0-9]{32}$') {
                Remove-Item -LiteralPath $resolvedStage -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
    }
    return $exitCode
}

function Test-ProtectedHidClientPath {
    param([string]$Path)

    $directory = [IO.Path]::GetDirectoryName($Path)
    $programRoots = @($env:ProgramW6432, $env:ProgramFiles, [Environment]::GetEnvironmentVariable('ProgramFiles(x86)'))
    $protectedRoot = $programRoots | Where-Object {
        $_ -and $directory.StartsWith($_.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)
    } | Select-Object -First 1
    if (-not $protectedRoot) { return $false }

    $trusted = @(
        'S-1-5-18', 'S-1-5-32-544',
        'S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464'
    )
    $writeRights = [Security.AccessControl.FileSystemRights]'Write, Delete, DeleteSubdirectoriesAndFiles, ChangePermissions, TakeOwnership'
    $paths = @($directory)
    $ancestor = [IO.Directory]::GetParent($directory)
    while ($ancestor -and $ancestor.FullName.StartsWith($protectedRoot, [StringComparison]::OrdinalIgnoreCase)) {
        $paths += $ancestor.FullName
        $ancestor = $ancestor.Parent
    }
    $paths += @(Get-ChildItem -LiteralPath $directory -Force -Recurse | ForEach-Object FullName)
    foreach ($item in $paths) {
        if ((Get-Item -LiteralPath $item -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { return $false }
        $acl = Get-Acl -LiteralPath $item
        $sidType = [Security.Principal.SecurityIdentifier]
        if ($acl.GetOwner($sidType).Value -notin $trusted) { return $false }
        foreach ($rule in $acl.GetAccessRules($true, $true, $sidType)) {
            if ($rule.AccessControlType -eq 'Allow' -and ($rule.FileSystemRights -band $writeRights) -and
                -not ($rule.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -and
                $rule.IdentityReference.Value -notin $trusted) { return $false }
        }
    }
    return $true
}

function Register-MaestroHidClient {
    param([string]$Path)

    $executable = (Get-Item -LiteralPath $Path).FullName
    if ($executable.StartsWith('\\') -or [IO.Path]::GetFileName($executable) -ine 'GremlinEx.exe') {
        throw 'Select an installed, local GremlinEx.exe.'
    }
    $digest = (Get-FileHash -LiteralPath $executable -Algorithm SHA256).Hash
    $access = if (Test-ProtectedHidClientPath $executable) { 'standard' } else { 'administrator' }
    $root = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine,
        [Microsoft.Win32.RegistryView]::Registry64)
    try {
        $key = $root.CreateSubKey('SOFTWARE\EMCS\GremlinEx\MaestroHidClients')
        try {
            $previous = $key.GetValue($executable)
            if ($previous -is [string[]] -and $previous.Count -eq 2 -and
                $previous[0] -eq $digest -and $previous[1] -eq $access) { return }
            $key.SetValue($executable, [string[]]@($digest, $access), [Microsoft.Win32.RegistryValueKind]::MultiString)
        } finally { $key.Dispose() }
    } finally { $root.Dispose() }

    # Older Bridge releases only check for the first HID registration at startup.
    $service = Get-Service -Name 'GEXMaestroBridgeService' -ErrorAction SilentlyContinue
    if ($service) {
        Restart-Service -InputObject $service
    }
}

# Dot-sourcing exposes the functions for verification without running an installer.
if ($MyInvocation.InvocationName -eq '.') { return }
if ($RegisterHidClient) {
    try {
        Register-MaestroHidClient $RegisterHidClient
        exit 0
    } catch {
        Write-Warning "Unable to register the GremlinEx HID client: $_"
        exit 1
    }
}
if ($CheckOnly) {
    try {
        if ($Component -ne 'bridge') { throw 'CheckOnly is supported for the bridge component.' }
        if (-not $StatusFile) { throw 'StatusFile is required when checking bridge updates.' }
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Write-BridgeUpdateStatus (Get-BridgeUpdateStatus -CheckConnection -SkipReleaseCheck:$ConnectionOnly) $StatusFile
        exit 0
    } catch {
        Write-Warning "Unable to check the bridge version: $_"
        exit 1
    }
}
exit (Invoke-DependencyInstall $Component ([bool]$Silent) ([bool]$InstallRail))
