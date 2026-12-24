# Exercise the real setup only on a fresh, disposable GitHub-hosted Windows runner.
$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:RUNNER_OS -ne 'Windows') {
    throw 'This test requires a disposable GitHub-hosted Windows runner.'
}
$root = Join-Path $env:RUNNER_TEMP ('Planner-test-' + [guid]::NewGuid())
$target = Join-Path $root 'Планер для теста'
$dist = Join-Path $PSScriptRoot '..\dist'
$setup = Join-Path $dist 'PlannerSetup.exe'
$exe = Join-Path $target 'Planner.exe'
$runKey = 'HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run'
$runName = 'Planner.Tasks.Desktop'
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\skyline.Planner.Desktop_is1'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Планер.lnk'
$desktop = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Планер.lnk'

function Read-PlannerStartup {
    [Microsoft.Win32.Registry]::GetValue($runKey, $runName, $null)
}

function Invoke-PlannerSetupTest([string]$File, [string]$Step, [string]$Options) {
    $log = Join-Path $root "$Step.log"
    $arguments = '/SP- /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG="' + $log + '" ' + $Options
    $process = Start-Process -FilePath $File -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        Get-Content -LiteralPath $log -Tail 60
        throw "$Step failed ($($process.ExitCode))"
    }
    Select-String -LiteralPath $log -Pattern 'WebView2|bootstrapper' | ForEach-Object { Write-Host $_.Line }
}

if ((Read-PlannerStartup) -or (Test-Path $uninstallKey) -or (Test-Path $shortcut) -or (Test-Path $desktop)) {
    throw 'Runner has a previous Planner installation.'
}
New-Item -ItemType Directory -Path $root | Out-Null
$options = '/DIR="' + $target + '" '
Invoke-PlannerSetupTest $setup 'install' $options
if (Read-PlannerStartup) { throw 'Autostart must be opt-in' }
if (Test-Path $desktop) { throw 'Desktop shortcut must be opt-in' }
if (!(Test-Path $shortcut) -or !(Test-Path $uninstallKey)) { throw 'Missing installation entry' }
if ((Get-FileHash $exe).Hash -ne (Get-FileHash (Join-Path $dist 'Planner.exe')).Hash) {
    throw 'Installed EXE differs from the release'
}

$keep = Join-Path $target 'user-file.txt'
Set-Content -LiteralPath $keep -Value 'preserve'
Invoke-PlannerSetupTest $setup 'enable' ($options + '/TASKS="autostart,desktopicon"')
if ((Read-PlannerStartup) -ne ('"' + $exe + '"')) { throw 'Autostart command mismatch' }
if (!(Test-Path $desktop)) { throw 'Missing desktop shortcut' }
# Ask Windows Shell for the Unicode path. Compare files even if the shell returns an 8.3 alias.
$shell = New-Object -ComObject Shell.Application
$desktopFolder = $shell.NameSpace((Split-Path -Parent $desktop))
$destination = $desktopFolder.ParseName((Split-Path -Leaf $desktop)).GetLink.Path
Write-Host "Desktop shortcut points to '$destination', expected '$exe'"
python -c "import os, sys; sys.exit(0 if os.path.samefile(sys.argv[1], sys.argv[2]) else 1)" "$destination" "$exe"
if ($LASTEXITCODE -ne 0) { throw 'Desktop shortcut target mismatch' }
$runtime = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
$versions = @(("HKCU:\" + $runtime), ("HKLM:\SOFTWARE\WOW6432Node\" + $runtime.Substring(9)))
$found = foreach ($key in $versions) {
    (Get-ItemProperty -LiteralPath $key -ErrorAction SilentlyContinue).pv
}
if (!($found | Where-Object { [version]$_ -gt [version]'0.0.0.0' })) { throw 'WebView2 missing' }
Invoke-PlannerSetupTest (Join-Path $target 'unins000.exe') 'uninstall' ''
if ((Test-Path $exe) -or (Test-Path $shortcut) -or (Test-Path $desktop) -or (Test-Path $uninstallKey) -or (Read-PlannerStartup)) {
    throw 'Incomplete removal'
}
if (!(Test-Path $keep)) { throw 'Uninstaller deleted unrelated data' }
Write-Host 'Installation, WebView2, desktop shortcut, autostart, uninstall and data preservation passed.'
