# Compare the two Release executables without launching either one.
[CmdletBinding()]
param(
    [string]$Root = ".",
    [string]$Bin = "build-verify/Release",
    [string]$ExpectedPiano,
    [string]$ExpectedCli,
    [switch]$HostedScan
)
$ErrorActionPreference = 'Stop'
$commit = git -C $Root rev-parse --verify 'HEAD^{commit}'
if ($LASTEXITCODE -or $commit -notmatch '^[0-9a-f]{40}$') { throw 'No source revision' }
$folder = (Resolve-Path -LiteralPath (Join-Path $Root $Bin)).Path
$expected = [ordered]@{'Piano.exe' = $ExpectedPiano; 'atelier.exe' = $ExpectedCli}
$digests = @{}
foreach ($file in $expected.Keys) {
    $path = Join-Path $folder $file
    $actual = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Output "Atelier-SHA256 $commit $file $actual"
    $digests[$file] = $actual
}
if ($HostedScan) {
    if ($env:GITHUB_ACTIONS -ne 'true' -or $env:ATELIER_RUNNER -ne 'github-hosted') {
        throw 'Use the hosted scan only on a GitHub-hosted Windows runner'
    }
    $service = Get-Service -Name WinDefend -ErrorAction SilentlyContinue
    if (!$service -or $service.Status -ne 'Running' -or !(Get-Command Start-MpScan -ErrorAction SilentlyContinue)) {
        Write-Output 'Atelier-Defender unavailable on this runner'
    } else {
        $status = Get-MpComputerStatus
        if (!$status.AntivirusEnabled) {
            Write-Output 'Atelier-Defender unavailable on this runner'
        } else {
            foreach ($file in $expected.Keys) {
                $path = Join-Path $folder $file
                Start-MpScan -ScanType CustomScan -ScanPath $path -ErrorAction Stop
                $found = @(Get-MpThreatDetection -ErrorAction Stop | Where-Object {
                    $_.Resources | Where-Object { $_ -match [regex]::Escape($path) }
                })
                if ($found.Count) { throw "Defender reported a detection for $file" }
                if ((Get-FileHash -LiteralPath $path).Hash -ne $digests[$file]) { throw "Changed during scan: $file" }
                Write-Output "Atelier-Defender $file completed $($status.AntivirusSignatureVersion)"
            }
        }
    }
}
foreach ($file in $expected.Keys) {
    if ($expected[$file] -and $expected[$file] -ne $digests[$file]) { throw "Different executable: $file" }
}
