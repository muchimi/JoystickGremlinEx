param(
    [Parameter(Mandatory)][ValidateRange(1024, 65534)][int]$Port,
    [Parameter(Mandatory)][string]$Program,
    [switch]$AddIfMissing
)

$ErrorActionPreference = 'Stop'
$privateProfile = 2

function Test-PortMatch([string]$Ports) {
    if ($Ports -in '', '*', 'Any') { return $true }
    foreach ($part in $Ports.Split(',')) {
        $part = $part.Trim()
        if ($part -match '^\d+$' -and [int]$part -eq $Port) { return $true }
        if ($part -match '^(\d+)\s*-\s*(\d+)$' -and $Port -ge [int]$Matches[1] -and $Port -le [int]$Matches[2]) {
            return $true
        }
    }
    return $false
}

function Get-RuleStatus($Policy) {
    if (($Policy.CurrentProfileTypes -band $privateProfile) -and $Policy.LocalPolicyModifyState -eq 2) { return 3 }
    $found = $false
    foreach ($rule in $Policy.Rules) {
        if (!$rule.Enabled -or $rule.Direction -ne 1 -or $rule.Protocol -notin 6, 256) { continue }
        if (!($rule.Profiles -band $privateProfile) -or !(Test-PortMatch $rule.LocalPorts)) { continue }
        $application = [Environment]::ExpandEnvironmentVariables([string]$rule.ApplicationName)
        if ($application -and $application -ne $Program) { continue }
        if ($rule.ServiceName -or $rule.LocalAppPackageId -or $rule.LocalUserOwner -or
            $rule.LocalUserAuthorizedList -or $rule.RemoteUserAuthorizedList -or
            $rule.RemoteMachineAuthorizedList -or $rule.SecureFlags -or $rule.Interfaces -or
            $rule.InterfaceTypes -notin $null, '', 'All') { continue }
        if ($rule.LocalAddresses -notin $null, '', '*', 'Any' -or
            $rule.RemotePorts -notin $null, '', '*', 'Any') { continue }
        # Windows can represent the IPv4 and IPv6 subnet scopes separately.
        $remote = ([string]$rule.RemoteAddresses).Split(',').Trim()
        $coversLan = $remote -contains 'LocalSubnet' -or $remote -contains 'LocalSubnet4' -or
            ($remote | Where-Object { $_ -in '', '*', 'Any' })
        if (!$coversLan) { continue }
        if ($rule.Action -eq 0) { return 3 }
        if ($rule.Action -eq 1) { $found = $true }
    }
    if ($found) { return 0 }
    if (($Policy.CurrentProfileTypes -band $privateProfile) -and $Policy.LocalPolicyModifyState -eq 1) { return 4 }
    return 2
}

try {
    $policy = New-Object -ComObject HNetCfg.FwPolicy2
    $status = Get-RuleStatus $policy
    if ($status -eq 2 -and $AddIfMissing) {
        $rule = New-Object -ComObject HNetCfg.FWRule
        $rule.Name = "GremlinEx Overlay HTTP $Port"
        $rule.ApplicationName = $Program
        $rule.Protocol = 6
        $rule.LocalPorts = [string]$Port
        $rule.RemoteAddresses = 'LocalSubnet'
        $rule.Direction = 1
        $rule.Action = 1
        $rule.Profiles = $privateProfile
        $rule.Enabled = $true
        $policy.Rules.Add($rule)
        $status = Get-RuleStatus $policy
    }
    exit $status
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
