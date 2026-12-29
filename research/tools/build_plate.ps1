[CmdletBinding()]
param([string]$Arch = 'native')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$build = Join-Path $root 'build-plate'
New-Item -ItemType Directory $build -Force | Out-Null
$nvcc = (Get-Command nvcc.exe -ErrorAction Stop).Source
$locator = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = & $locator -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vs) { throw 'MSVC x64 build tools required' }
$vc = Join-Path $vs 'VC\Auxiliary\Build\vcvars64.bat'
$envLines = & cmd.exe /d /c "call `"$vc`" >nul && set"
if ($LASTEXITCODE -ne 0) { throw "Failed to configure MSVC ($vc)" }
$original = @{}
Push-Location $build
try {
    foreach ($line in $envLines) {
        $name,$value = $line -split '=',2
        if ($name -and ([Environment]::GetEnvironmentVariable($name) -cne $value)) {
            $original[$name] = [Environment]::GetEnvironmentVariable($name)
            [Environment]::SetEnvironmentVariable($name,$value)
        }
    }
    & $nvcc -std=c++17 -O3 "-arch=$Arch" -Xcompiler=/utf-8 -o plate.exe (Join-Path $root 'research\soundboard\plate.cu')
    if ($LASTEXITCODE -ne 0) { throw 'CUDA soundboard build failed' }
} finally {
    Pop-Location
    foreach ($name in $original.Keys) { [Environment]::SetEnvironmentVariable($name,$original[$name]) }
}
