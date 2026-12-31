$ErrorActionPreference = 'Stop'
$helper = Join-Path $PSScriptRoot 'release.ps1'
$status = Join-Path ([IO.Path]::GetTempPath()) ('gremlinex-test-' + [guid]::NewGuid() + '.txt')
$downloadBase = 'https://github.com/muchimi/JoystickGremlinEx/releases/download'

function New-Asset($Name, $Tag = 'm77_series') {
    [pscustomobject]@{
        name = $Name
        state = 'uploaded'
        browser_download_url = "$downloadBase/$Tag/$Name"
    }
}

function Invoke-RestMethod($Uri, $Headers, $TimeoutSec) {
    switch -CaseSensitive ($Uri) {
        'https://api.github.com/repos/muchimi/JoystickGremlinEx/releases/latest' {
            return $latestRelease
        }
        'https://api.github.com/repos/muchimi/JoystickGremlinEx/releases?per_page=100' {
            # Windows PowerShell can return the JSON array as a single pipeline object.
            return ,$releases
        }
        default { throw "Unexpected release endpoint: $Uri" }
    }
}

function Assert-Update($Current, $Expected = '', $Tag = 'm77_series') {
    & $helper -Action check-installer -CurrentVersion $Current -Destination $status
    if ($LASTEXITCODE -ne 0) { throw "Update check failed for $Current." }
    if ($Expected) {
        $lines = @(Get-Content -LiteralPath $status)
        if ($lines.Count -ne 2 -or $lines[0] -cne $Expected -or
            $lines[1] -cne "$downloadBase/$Tag/$Expected") {
            throw "Unexpected update result for $Current."
        }
        Remove-Item -LiteralPath $status
    } elseif (Test-Path -LiteralPath $status) {
        throw "An update was offered for $Current."
    }
}

$otherHost = New-Asset 'GremlinEx-Setup-1.0ex-m99.exe'
$otherHost.browser_download_url = 'https://example.com/redirect'
$incomplete = New-Asset 'GremlinEx-Setup-1.0ex-m98.exe'
$incomplete.state = 'starter'
$releases = @(
    [pscustomobject]@{
        tag_name = 'm77_series'
        draft = $false
        prerelease = $false
        assets = @(
            (New-Asset 'GremlinEx-Setup-1.0ex-m77T99.exe')
            (New-Asset 'GremlinEx-Setup-1.0ex-m77T110.exe')
            (New-Asset 'GremlinEx-Setup-1.0ex-m77T110A.exe')
            (New-Asset 'gremlinEx_1_0_m77T111.zip')
            (New-Asset 'GremlinEx-Setup-1.0ex-m78.exe')
            (New-Asset 'GremlinEx-Setup-1.0ex-m77T113.exe' 'test')
            $otherHost
            $incomplete
        )
    }
    [pscustomobject]@{
        tag_name = 'm78_series'
        draft = $false
        prerelease = $false
        assets = @((New-Asset 'GremlinEx-Setup-1.0ex-m78.exe' 'm78_series'))
    }
)
$latestRelease = $releases[0]

try {
    Assert-Update '1.0ex-m77T99' 'GremlinEx-Setup-1.0ex-m77T110A.exe'
    Assert-Update '1.0ex-m77T110' 'GremlinEx-Setup-1.0ex-m77T110A.exe'
    Assert-Update '1.0ex-m77T110A'
    Assert-Update '1.0ex-m77T111'
    Assert-Update '1.0ex-m77'
    $latestRelease.assets += New-Asset 'GremlinEx-Setup-1.0ex-m77RC2.exe'
    Assert-Update '1.0ex-m77T999' 'GremlinEx-Setup-1.0ex-m77RC2.exe'
    $latestRelease.assets += New-Asset 'GremlinEx-Setup-1.0ex-m77R1.exe'
    Assert-Update '1.0ex-m77RC999' 'GremlinEx-Setup-1.0ex-m77R1.exe'
    Assert-Update '1.0ex-m77R1'
    $latestRelease = $releases[1]
    Assert-Update '1.0ex-m77T110' 'GremlinEx-Setup-1.0ex-m78.exe' 'm78_series'
    $latestRelease.prerelease = $true
    Assert-Update '1.0ex-m77T110'
    $latestRelease.prerelease = $false
    $latestRelease.draft = $true
    Assert-Update '1.0ex-m77T110'
    $latestRelease.draft = $false
    & $helper -Action list -Destination $status
    if (((Get-Content -LiteralPath $status) -join ',') -cne 'gremlinEx_1_0_m77T111.zip') {
        throw 'The online installer ZIP list changed.'
    }
    Write-Host 'GremlinEx release checks passed.'
} finally {
    if (Test-Path -LiteralPath $status) { Remove-Item -LiteralPath $status }
}
