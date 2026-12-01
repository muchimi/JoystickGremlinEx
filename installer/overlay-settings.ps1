[CmdletBinding(DefaultParameterSetName = 'Configure')]
param(
    [Parameter(Mandatory)][string]$Program,
    [Parameter(Mandatory, ParameterSetName = 'Configure')]
    [ValidateSet('enabled', 'disabled')][string]$Overlay,
    [Parameter(Mandatory, ParameterSetName = 'Example')][switch]$InstallExample
)

$ErrorActionPreference = 'Stop'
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
    if ($InstallExample) {
        $name = 'SC Ex Example.gexoverlay'
        $source = Join-Path (Split-Path -LiteralPath $Program) "_internal\examples\$name"
        $destination = Join-Path $folder $name
        [void][IO.Directory]::CreateDirectory($folder)
        if (![IO.File]::Exists($destination)) {
            $pending = Join-Path $folder ([IO.Path]::GetRandomFileName())
            try {
                [IO.File]::Copy($source, $pending)
                [IO.File]::Move($pending, $destination)
            } catch [IO.IOException] {
                if (![IO.File]::Exists($destination)) { throw }
            } finally {
                [IO.File]::Delete($pending)
            }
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
