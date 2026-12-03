[CmdletBinding(DefaultParameterSetName = 'Configure')]
param(
    [Parameter(Mandatory)][string]$Program,
    [Parameter(Mandatory, ParameterSetName = 'Configure')]
    [ValidateSet('enabled', 'disabled')][string]$Overlay,
    [Parameter(Mandatory, ParameterSetName = 'Examples')][switch]$InstallExamples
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

function Test-ExampleConflict([string]$Destination, $Files) {
    if ([IO.File]::Exists($Destination)) { return $true }
    foreach ($file in $Files) {
        $target = Join-Path $Destination $file.RelativePath
        $parent = Split-Path -LiteralPath $target
        while ($parent -ne $Destination) {
            if ([IO.File]::Exists($parent)) { return $true }
            $parent = Split-Path -LiteralPath $parent
        }
        if ([IO.Directory]::Exists($target)) { return $true }
        if ([IO.File]::Exists($target) -and (Get-DemoHash $target) -cne (Get-DemoHash $file.Source)) {
            return $true
        }
    }
    return $false
}

function Copy-Examples([string]$Source, [string]$Destination) {
    $sourceDirectory = Get-Item -LiteralPath $Source
    if (!$sourceDirectory.PSIsContainer) { throw "Examples source is not a folder: '$Source'." }
    $prefixLength = $sourceDirectory.FullName.Length + 1
    $files = @(Get-ChildItem -LiteralPath $sourceDirectory.FullName -Recurse -File | ForEach-Object {
        $relative = $_.FullName.Substring($prefixLength)
        if ($relative -notmatch '(^|\\)__pycache__(\\|$)' -and $_.Extension -ne '.pyc') {
            [pscustomobject]@{ Source = $_.FullName; RelativePath = $relative }
        }
    })
    if ($files.Count -eq 0) { throw "No bundled examples were found in '$Source'." }

    # Choosing a separate complete copy keeps an edited profile and its sidecar together.
    [void][IO.Directory]::CreateDirectory($Destination)
    $targetFolder = $Destination
    for ($copy = 1; (Test-ExampleConflict $targetFolder $files); $copy++) {
        $name = if ($copy -eq 1) { 'Bundled examples' } else { "Bundled examples ($copy)" }
        $targetFolder = Join-Path $Destination $name
    }
    foreach ($file in $files) {
        $target = Join-Path $targetFolder $file.RelativePath
        if ([IO.File]::Exists($target)) {
            if ((Get-DemoHash $target) -ceq (Get-DemoHash $file.Source)) { continue }
            throw "An examples file changed during setup: '$target'."
        }
        $parent = Split-Path -LiteralPath $target
        [void][IO.Directory]::CreateDirectory($parent)
        $pending = Join-Path $parent ([IO.Path]::GetRandomFileName())
        try {
            [IO.File]::Copy($file.Source, $pending)
            [IO.File]::Move($pending, $target)
        } finally {
            [IO.File]::Delete($pending)
        }
    }
    return $targetFolder
}

try {
    # Setup runs this step as the original user so both HKCU and the profile path match GremlinEx.
    if ([string]::IsNullOrWhiteSpace($env:USERPROFILE)) { throw 'The Windows user profile path is unavailable.' }
    $folder = Join-Path $env:USERPROFILE 'Joystick Gremlin Ex'
    $settings = Get-ItemProperty -LiteralPath HKCU:\Software\GremlinEx -ErrorAction SilentlyContinue
    $versioned = $settings.enable_log_version
    if ($versioned -eq 'true' -or ($versioned -match '^\d+$' -and $versioned -match '[1-9]')) {
        $version = [Diagnostics.FileVersionInfo]::GetVersionInfo($Program).ProductVersion
        if ($version -notmatch '^([\w.-]+)\s*\(([\w.-]*)\)$') {
            throw "Cannot find the data folder for GremlinEx version '$version'."
        }
        $versionParts = @($Matches[1], $Matches[2]) -ne ''
        $suffix = ($versionParts -join '_').Replace('.', '_').ToLowerInvariant()
        $folder += "_$suffix"
    }
    if ($InstallExamples) {
        $examples = Join-Path (Split-Path -LiteralPath $Program) '_internal\examples'
        $destination = Join-Path $folder 'examples'
        $installed = Copy-Examples $examples $destination
        [Console]::Out.WriteLine("Examples installed in '$installed'.")
        if ($installed -ne $destination) { exit 2 }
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
