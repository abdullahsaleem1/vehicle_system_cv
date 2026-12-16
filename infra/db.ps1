<#
.SYNOPSIS
  Manage the local, portable PostgreSQL 17 server used by IVVSP.

.DESCRIPTION
  Binaries live in infra/pg/pgsql (official EnterpriseDB zip, no installer),
  data lives in infra/pgdata. Both folders are git-ignored.
  Credentials are read from services/api/.env (create it with scripts/init_env.py).

.EXAMPLE
  .\infra\db.ps1 init     # one-time: create the cluster, role and database
  .\infra\db.ps1 start
  .\infra\db.ps1 status
  .\infra\db.ps1 stop
  .\infra\db.ps1 psql     # interactive SQL shell
  .\infra\db.ps1 backup   # pg_dump to infra/backups (NFR-12)
#>
param([Parameter(Mandatory)][ValidateSet('init','start','stop','status','psql','backup','restore')][string]$Command,
      [string]$File)

$ErrorActionPreference = 'Stop'
$Root    = Split-Path -Parent $PSScriptRoot
$Bin     = Join-Path $PSScriptRoot 'pg\pgsql\bin'
$Data    = Join-Path $PSScriptRoot 'pgdata'
$Log     = Join-Path $PSScriptRoot 'pgdata.log'
$Backups = Join-Path $PSScriptRoot 'backups'
$EnvFile = Join-Path $Root 'services\api\.env'
$Port    = 5433

if (-not (Test-Path (Join-Path $Bin 'postgres.exe'))) { throw "PostgreSQL binaries not found in $Bin" }
if (-not (Test-Path $EnvFile)) { throw "Missing $EnvFile. Run: .\yolo_env\Scripts\python.exe services\api\scripts\init_env.py" }

$envMap = @{}
Get-Content $EnvFile | Where-Object { $_ -match '^\s*([A-Z_]+)\s*=\s*(.*)$' } | ForEach-Object { $envMap[$Matches[1]] = $Matches[2].Trim() }
$SuperPw = $envMap['PG_SUPERUSER_PASSWORD']
if ($envMap['IVVSP_DATABASE_URL'] -notmatch '://([^:]+):([^@]+)@[^:/]+:(\d+)/(\w+)') { throw 'Cannot parse IVVSP_DATABASE_URL in .env' }
$AppUser, $AppPw, $Port, $DbName = $Matches[1], $Matches[2], [int]$Matches[3], $Matches[4]

function Invoke-Pg([string]$exe, [string[]]$pgArgs) {
    & (Join-Path $Bin $exe) @pgArgs
    if ($LASTEXITCODE -ne 0) { throw "$exe failed with exit code $LASTEXITCODE" }
}

switch ($Command) {
  'init' {
    if (Test-Path (Join-Path $Data 'PG_VERSION')) { Write-Host "Cluster already exists at $Data"; break }
    $pw = New-TemporaryFile
    try {
      Set-Content -Path $pw -Value $SuperPw -NoNewline -Encoding ascii
      Invoke-Pg 'initdb.exe' @('-D', $Data, '-U', 'postgres', '--pwfile', $pw.FullName, '-A', 'scram-sha-256', '-E', 'UTF8', '--locale=C')
    } finally { Remove-Item $pw -Force }
    Add-Content (Join-Path $Data 'postgresql.conf') "`nport = $Port`nlisten_addresses = '127.0.0.1'`ntimezone = 'UTC'`nmax_connections = 300`nshared_buffers = 512MB`n"
    Invoke-Pg 'pg_ctl.exe' @('-D', $Data, '-l', $Log, '-w', 'start')
    $env:PGPASSWORD = $SuperPw
    Invoke-Pg 'psql.exe' @('-h', '127.0.0.1', '-p', $Port, '-U', 'postgres', '-v', 'ON_ERROR_STOP=1', '-c', "CREATE ROLE $AppUser LOGIN PASSWORD '$AppPw';")
    Invoke-Pg 'psql.exe' @('-h', '127.0.0.1', '-p', $Port, '-U', 'postgres', '-v', 'ON_ERROR_STOP=1', '-c', "CREATE DATABASE $DbName OWNER $AppUser;")
    Write-Host "Initialised cluster, role '$AppUser' and database '$DbName' on 127.0.0.1:$Port (server is running)."
  }
  'start'  {
    & (Join-Path $Bin 'pg_ctl.exe') -D $Data status *> $null
    if ($LASTEXITCODE -eq 0) { Write-Host 'PostgreSQL is already running.' }
    else { Invoke-Pg 'pg_ctl.exe' @('-D', $Data, '-l', $Log, '-w', 'start') }
  }
  'stop'   { Invoke-Pg 'pg_ctl.exe' @('-D', $Data, '-m', 'fast', '-w', 'stop') }
  'status' { & (Join-Path $Bin 'pg_ctl.exe') -D $Data status }
  'psql'   { $env:PGPASSWORD = $AppPw; & (Join-Path $Bin 'psql.exe') -h 127.0.0.1 -p $Port -U $AppUser $DbName }
  'backup' {
    New-Item -ItemType Directory -Force $Backups | Out-Null
    $out = Join-Path $Backups ("ivvsp_{0:yyyyMMdd_HHmmss}.dump" -f (Get-Date))
    $env:PGPASSWORD = $AppPw
    Invoke-Pg 'pg_dump.exe' @('-h', '127.0.0.1', '-p', $Port, '-U', $AppUser, '-F', 'c', '-f', $out, $DbName)
    Write-Host "Backup written to $out"
  }
  'restore' {
    if (-not $File) { throw 'Pass -File <backup.dump>' }
    $env:PGPASSWORD = $AppPw
    Invoke-Pg 'pg_restore.exe' @('-h', '127.0.0.1', '-p', $Port, '-U', $AppUser, '-d', $DbName, '--clean', '--if-exists', $File)
    Write-Host "Restored $File"
  }
}
