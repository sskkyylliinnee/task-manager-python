$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path -LiteralPath '.env')) {
    $password = [Guid]::NewGuid().ToString('N')
    $config = (Get-Content -Raw -Encoding utf8 .env.example).Replace('POSTGRES_PASSWORD=', "POSTGRES_PASSWORD=$password")
    [System.IO.File]::WriteAllText((Join-Path $PWD '.env'), $config, [System.Text.UTF8Encoding]::new($false))
}
docker compose up --build -d --wait
if ($LASTEXITCODE -ne 0) { throw 'Check Docker Desktop and docker compose logs' }
Write-Output 'http://127.0.0.1:8000'
