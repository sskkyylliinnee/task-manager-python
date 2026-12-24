# Run after build_windows.py. All build tools stay inside the project directory.
[CmdletBinding()]
param([string]$Compiler)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$build = Join-Path $PSScriptRoot 'build'
$dist = Join-Path $PSScriptRoot 'dist'
$app = Get-Item -LiteralPath (Join-Path $dist 'Planner.exe')
$version = (Get-Content -Raw -LiteralPath (Join-Path $build 'build.json') | ConvertFrom-Json).version
if ($version -notmatch '^0\.[1-9][0-9]*(\.[1-9][0-9]*)?$') { throw 'Invalid build version' }
$fileVersion = ($version + '.0.0').Split('.')[0..3] -join '.'

if (!$Compiler) {
    $tools = Join-Path $build 'inno-6.7.4'
    $Compiler = Join-Path $tools 'ISCC.exe'
    if (!(Test-Path -LiteralPath $Compiler)) {
        $package = Join-Path $build 'innosetup-6.7.4.exe'
        $url = 'https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe'
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $package -TimeoutSec 120
        $expected = 'a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c'
        if ((Get-FileHash -LiteralPath $package -Algorithm SHA256).Hash -ne $expected) {
            throw 'Inno Setup SHA-256 mismatch'
        }
        $arguments = '/PORTABLE=1 /CURRENTUSER /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOICONS /SP- /DIR="' + $tools + '"'
        $process = Start-Process -FilePath $package -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw "Inno Setup failed ($($process.ExitCode))" }
    }
}

$bootstrapper = Join-Path $build 'MicrosoftEdgeWebview2Setup.exe'
Invoke-WebRequest -UseBasicParsing -Uri 'https://go.microsoft.com/fwlink/p/?LinkId=2124703' -OutFile $bootstrapper -TimeoutSec 90
$signature = Get-AuthenticodeSignature -FilePath $bootstrapper
if ($signature.Status -ne 'Valid' -or
    $signature.SignerCertificate.GetNameInfo('SimpleName', $false) -ne 'Microsoft Corporation') {
    throw 'WebView2 bootstrapper signature verification failed'
}
$hash = (Get-FileHash -LiteralPath $bootstrapper -Algorithm SHA256).Hash
Write-Host "Building Planner $version from $($app.Name) with Microsoft WebView2 bootstrapper $hash"

# Write the compiler input with a UTF-8 BOM so Russian strings survive any system locale.
$script = Join-Path $build 'Planner.iss'
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'installer\Planner.iss'))
[IO.File]::WriteAllText($script, $source, [Text.UTF8Encoding]::new($true))
& $Compiler /Qp "/DPlannerVersion=$version" "/DFileVersion=$fileVersion" "/DBootstrapperHash=$hash" $script
if ($LASTEXITCODE -ne 0) { throw "ISCC failed ($LASTEXITCODE)" }
Get-FileHash -LiteralPath (Join-Path $dist 'PlannerSetup.exe') -Algorithm SHA256
