[CmdletBinding(DefaultParameterSetName = 'Configure')]
param(
    [Parameter(Mandatory)][string]$Program,
    [Parameter(Mandatory, ParameterSetName = 'Configure')]
    [ValidateSet('enabled', 'disabled')][string]$Overlay,
    [Parameter(Mandatory, ParameterSetName = 'Example')][string]$ExampleName,
    [Parameter(ParameterSetName = 'Example')][switch]$ReplaceExisting
)

$ErrorActionPreference = 'Stop'

function Get-DemoHash([string]$Path) {
    $hash = [Security.Cryptography.SHA256]::Create()
    try {
        $stream = [IO.File]::OpenRead($Path)
        try {
            return [Convert]::ToBase64String($hash.ComputeHash($stream))
        } finally {
            $stream.Dispose()
        }
    } finally {
        $hash.Dispose()
    }
}

try {
    # Setup runs this step as the original user so both HKCU and the profile path match GremlinEx.
    $folder = Join-Path $env:USERPROFILE 'Joystick Gremlin Ex'
    $versioned = Get-ItemPropertyValue -Path HKCU:\Software\GremlinEx -Name enable_log_version -ErrorAction SilentlyContinue
    if ($versioned -eq 'true' -or ($versioned -match '^\d+$' -and $versioned -match '[1-9]')) {
        $version = [Diagnostics.FileVersionInfo]::GetVersionInfo($Program).ProductVersion
        if ($version -notmatch '^([\w.-]+)\s*\(([\w.-]*)\)$') {
            throw "Cannot find the data folder for GremlinEx version '$version'."
        }
        $versionParts = @($Matches[1], $Matches[2]) -ne ''
        $suffix = ($versionParts -join '_').Replace('.', '_').ToLowerInvariant()
        $folder += "_$suffix"
    }
    if ($ExampleName) {
        if ([IO.Path]::GetFileName($ExampleName) -ne $ExampleName -or
            [IO.Path]::GetExtension($ExampleName) -ne '.gexoverlay') {
            throw "Invalid demo overlay name: '$ExampleName'."
        }
        $examples = Join-Path (Split-Path -LiteralPath $Program) '_internal\examples'
        $source = Join-Path $examples $ExampleName
        $destination = Join-Path $folder $ExampleName
        $exists = [IO.File]::Exists($destination)
        if ($exists) {
            if ((Get-DemoHash $source) -ceq (Get-DemoHash $destination)) { exit 0 }
            # Setup can prompt before rerunning this copy with replacement authorized.
            if (!$ReplaceExisting) { exit 2 }
        }
        [void][IO.Directory]::CreateDirectory($folder)
        $pending = Join-Path $folder ([IO.Path]::GetRandomFileName())
        try {
            [IO.File]::Copy($source, $pending)
            if ($ReplaceExisting -and [IO.File]::Exists($destination)) {
                [IO.File]::Replace($pending, $destination, [NullString]::Value)
            } else {
                [IO.File]::Move($pending, $destination)
            }
        } catch [IO.IOException] {
            if (!$ReplaceExisting -and [IO.File]::Exists($destination)) { exit 2 }
            throw
        } finally {
            [IO.File]::Delete($pending)
        }
        exit 0
    }

    $path = Join-Path $folder 'config.json'
    $options = [pscustomobject]@{}
    if (Test-Path -LiteralPath $path) {
        $existing = [IO.File]::ReadAllText($path)
        if (![string]::IsNullOrWhiteSpace($existing)) {
            $options = ConvertFrom-Json -InputObject $existing
            if ($options -isnot [pscustomobject]) { throw 'GremlinEx config.json must contain a JSON object.' }
        }
    }
    $enabled = $Overlay -eq 'enabled'
    $options | Add-Member -NotePropertyName overlay_enabled -NotePropertyValue $enabled -Force
    $options | Add-Member -NotePropertyName overlay_web_services_enabled -NotePropertyValue $enabled -Force
    $port = 0
    if ($enabled) {
        # Keep the configured port and use the same bounds and default as GremlinEx.
        if ([int]::TryParse([string]$options.overlay_web_port, [ref]$port)) {
            $port = [Math]::Max(1024, [Math]::Min(65534, $port))
        } else {
            $port = 9100
        }
    }

    [void][IO.Directory]::CreateDirectory($folder)
    $temp = Join-Path $folder ([IO.Path]::GetRandomFileName())
    try {
        [IO.File]::WriteAllText($temp, (ConvertTo-Json -InputObject $options -Depth 100))
        if (Test-Path -LiteralPath $path) {
            [IO.File]::Replace($temp, $path, [NullString]::Value)
        } else {
            [IO.File]::Move($temp, $path)
        }
    } finally {
        if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force }
    }
    # The port is returned to elevated Setup; zero means the Web service was disabled.
    exit $port
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
