# Recreate the absolute source directory used by distribution/build_kit.py.
# MSVC includes the source location in names of types in unnamed namespaces.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Root,
    [Parameter(Mandatory)][ValidatePattern('\A(?:v[0-9]{1,12}|b2)kit\z')][string]$Kit,
    [string]$ExpectedPiano,
    [string]$ExpectedCli
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:ATELIER_RUNNER -ne 'github-hosted' -or !$IsWindows) {
    throw 'This job creates a fixed path only on a disposable GitHub-hosted Windows runner'
}
$checkout = (Resolve-Path -LiteralPath $Root).Path
$out = Join-Path 'D:/Work/Experiments/Piano-Physical-Sound/artifacts' $Kit
New-Item -ItemType Directory -Path $out | Out-Null
$archive = Join-Path $out 'source.zip'
git -C $checkout archive --format=zip --prefix=Atelier-src/ -o $archive HEAD
python -m zipfile -e $archive $out
$source = Join-Path $out 'Atelier-src'
$build = Join-Path $source 'build'
cmake --version
Push-Location -LiteralPath $source
try {
    cmake -S . -B build -G 'Visual Studio 18 2026' -A 'x64,version=10.0.26100.0' -DATELIER_BUILD_APPS=ON -DATELIER_BUILD_SHARED=ON -DBUILD_TESTING=ON -DATELIER_BUILD_BENCHMARKS=OFF
    cmake --build build --config Release --target Piano atelier -j 4
} finally {
    Pop-Location
}
python -B "$PSScriptRoot/windows_identity.py" $build
$bin = [IO.Path]::GetRelativePath($checkout, (Join-Path $build 'Release'))
if ($Kit -in 'v70kit', 'b2kit' -and $ExpectedPiano -and $ExpectedCli) {
    python -I -B "$PSScriptRoot/oldkit_ranges.py" (Join-Path $build 'Release')
}
& "$PSScriptRoot/verify_executables.ps1" -Root $checkout -Bin $bin -HostedScan -ExpectedPiano $ExpectedPiano -ExpectedCli $ExpectedCli
