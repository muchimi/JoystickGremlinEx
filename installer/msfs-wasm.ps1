[CmdletBinding(DefaultParameterSetName = 'Detect')]
param(
    [Parameter(Mandatory, ParameterSetName = 'Detect')]
    [switch]$Detect,
    [Parameter(Mandatory, ParameterSetName = 'Install')]
    [string]$PackageZip,
    [Parameter(Mandatory, ParameterSetName = 'Install')]
    [Parameter(Mandatory, ParameterSetName = 'Check')]
    [Parameter(Mandatory, ParameterSetName = 'ReadVersion')]
    [string]$WasmPath,
    [Parameter(Mandatory, ParameterSetName = 'Check')]
    [string]$Community,
    [Parameter(Mandatory, ParameterSetName = 'ReadVersion')]
    [switch]$ReadVersion
)

$ErrorActionPreference = 'Stop'

function Get-WasmVersion($Path) {
    $bytes = [IO.File]::ReadAllBytes($Path)
    if ($bytes.Length -lt 8 -or [BitConverter]::ToString($bytes, 0, 8) -ne '00-61-73-6D-01-00-00-00') {
        throw "Invalid WebAssembly file at '$Path'."
    }
    $tag = [regex]::Match([Text.Encoding]::ASCII.GetString($bytes), 'GremlinExModuleVersion=(\d+\.\d+\.\d+)\x00')
    if ($tag.Success) { [version]$tag.Groups[1].Value }
}

function Test-WasmUpdate($InstalledPath, $Candidate, $CandidateVersion) {
    $installed = Get-Item -LiteralPath $InstalledPath -ErrorAction SilentlyContinue
    if (-not $installed) { return 0 }
    if ($Candidate.LastWriteTimeUtc -le $installed.LastWriteTimeUtc) { return 4 }

    $installedVersion = Get-WasmVersion $installed.FullName
    if ($installedVersion -and $CandidateVersion -lt $installedVersion) { return 5 }
    return 0
}

function Find-CommunityFolder($ConfigDir, $DefaultPackagesDir, [switch]$SupportsCommunity2024) {
    $packages = $DefaultPackagesDir
    $config = Join-Path $ConfigDir 'UserCfg.opt'
    if (Test-Path -LiteralPath $config -PathType Leaf) {
        $setting = Select-String -LiteralPath $config -Pattern '^\s*InstalledPackagesPath\s+"([^"]+)"\s*$' |
            Select-Object -Last 1
        if ($setting) {
            $packages = $setting.Matches[0].Groups[1].Value
        }
    }

    $folders = @(Join-Path $packages 'Community')
    if ($SupportsCommunity2024) {
        $folders += Join-Path $packages 'Community2024'
    }
    $folders = @($folders | Where-Object { Test-Path -LiteralPath $_ -PathType Container })
    # Upgrade an existing package in place if either 2024 folder already holds it.
    $existing = $folders | Where-Object {
        Test-Path -LiteralPath (Join-Path $_ 'gremlinex-module') -PathType Container
    } | Select-Object -First 1
    if ($existing) { return $existing }
    $folders | Select-Object -First 1
}

function Install-Package($Community, $PackageZip, $Candidate, $CandidateVersion) {
    $destination = Join-Path $Community 'gremlinex-module'
    $existing = Get-Item -LiteralPath $destination -Force -ErrorAction SilentlyContinue
    if ($existing -and (-not $existing.PSIsContainer -or ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
        throw "Cannot replace a linked or non-directory package at $destination."
    }
    $decision = Test-WasmUpdate (Join-Path $destination 'modules\GremlinExModule.wasm') $Candidate $CandidateVersion
    if ($decision -eq 4) {
        Write-Output "Skipped $destination because the installed WASM timestamp is the same or newer."
        return
    }
    if ($decision -eq 5) {
        Write-Output "Skipped $destination because the installed WASM version is newer."
        return
    }

    $stage = Join-Path $Community ('.gremlinex-install-' + [guid]::NewGuid().ToString('N'))
    $backup = Join-Path $stage 'previous-package'
    $preserveBackup = $false
    [IO.Directory]::CreateDirectory($stage) | Out-Null
    try {
        $expanded = Join-Path $stage 'expanded'
        [IO.Compression.ZipFile]::ExtractToDirectory($PackageZip, $expanded)
        $packages = @(Get-ChildItem -LiteralPath $expanded -File -Filter 'manifest.json' -Recurse |
            Where-Object { $_.Directory.Name -eq 'gremlinex-module' })
        if ($packages.Count -ne 1) {
            throw 'The archive must contain exactly one gremlinex-module package.'
        }
        $manifest = $packages[0].FullName
        $source = $packages[0].DirectoryName
        $layout = Join-Path $source 'layout.json'
        $module = Join-Path $source 'modules\GremlinExModule.wasm'
        [IO.Directory]::CreateDirectory((Split-Path -Parent $module)) | Out-Null
        Copy-Item -LiteralPath $Candidate.FullName -Destination $module -Force
        $metadata = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
        $metadata.package_version = $CandidateVersion.ToString()
        [IO.File]::WriteAllText($manifest, ($metadata | ConvertTo-Json -Depth 10), [Text.UTF8Encoding]::new($false))

        # Regenerate layout metadata for the compiled WASM and the template assets.
        $content = @(Get-ChildItem -LiteralPath $source -File -Recurse |
            Where-Object { $_.FullName -notin $manifest, $layout } |
            Sort-Object FullName |
            ForEach-Object {
                [ordered]@{
                    path = $_.FullName.Substring($source.Length + 1).Replace('\', '/')
                    size = $_.Length
                    date = $_.LastWriteTimeUtc.ToFileTimeUtc()
                }
            })
        $json = @{ content = $content } | ConvertTo-Json -Depth 4
        [IO.File]::WriteAllText($layout, $json, [Text.UTF8Encoding]::new($false))

        if ($existing) {
            [IO.Directory]::Move($destination, $backup)
            $preserveBackup = $true
        }
        try {
            [IO.Directory]::Move($source, $destination)
            $preserveBackup = $false
            Write-Output "Installed GremlinEx WASM $CandidateVersion in $destination"
        } catch {
            if ($existing) {
                [IO.Directory]::Move($backup, $destination)
                $preserveBackup = $false
            }
            throw
        }
    } finally {
        # Leave the backup available if restoration also failed.
        if (-not $preserveBackup -and [IO.Path]::GetDirectoryName($stage) -eq $Community -and
                [IO.Path]::GetFileName($stage) -match '^\.gremlinex-install-[a-f0-9]{32}$') {
            Remove-Item -LiteralPath $stage -Recurse -Force
        }
    }
}

try {
    if (-not $Detect) {
        $candidate = Get-Item -LiteralPath $WasmPath
        $candidateVersion = Get-WasmVersion $candidate.FullName
        if (-not $candidateVersion) { throw 'The bundled WASM has no module version. Rebuild it from Module.hh.' }
        if ($ReadVersion) {
            $candidateVersion.ToString()
            exit 0
        }
        if ($PSCmdlet.ParameterSetName -eq 'Check') {
            exit (Test-WasmUpdate (Join-Path $Community 'gremlinex-module\modules\GremlinExModule.wasm') $candidate $candidateVersion)
        }
    }
    $store2020 = Join-Path $env:LOCALAPPDATA 'Packages\Microsoft.FlightSimulator_8wekyb3d8bbwe\LocalCache'
    $store2024 = Join-Path $env:LOCALAPPDATA 'Packages\Microsoft.Limitless_8wekyb3d8bbwe\LocalCache'
    $steam2020 = Join-Path $env:APPDATA 'Microsoft Flight Simulator'
    $steam2024 = Join-Path $env:APPDATA 'Microsoft Flight Simulator 2024'
    $retail2020 = Join-Path $env:LOCALAPPDATA 'MSFSPackages'
    $communities = @(
        Find-CommunityFolder $store2020 (Join-Path $store2020 'Packages')
        Find-CommunityFolder $steam2020 (Join-Path $steam2020 'Packages')
        Find-CommunityFolder $retail2020 $retail2020
        Find-CommunityFolder $store2024 (Join-Path $store2024 'Packages') -SupportsCommunity2024
        Find-CommunityFolder $steam2024 (Join-Path $steam2024 'Packages') -SupportsCommunity2024
    ) | ForEach-Object { [IO.Path]::GetFullPath($_) } | Sort-Object -Unique
    if (-not $communities) { exit 2 }
    if ($Detect) { exit 0 }
    if (Get-Process FlightSimulator, FlightSimulator2024 -ErrorAction SilentlyContinue) { exit 3 }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $failed = $false
    foreach ($community in $communities) {
        try {
            Install-Package $community $PackageZip $candidate $candidateVersion
        } catch {
            Write-Warning "Unable to install the GEX WASM package in '$community': $_"
            $failed = $true
        }
    }
    exit [int]$failed
} catch {
    Write-Warning "$_"
    exit 1
}
