# Start PostgreSQL (if needed) and the IVVSP API on all interfaces, port 8080.
# Usage:  powershell -ExecutionPolicy Bypass -File infra\start_api.ps1 [-Workers 4] [-Port 8080]
#
# Several worker processes are used because one Python process tops out at about 160 req/s.
# With 4 workers the API serves 500 concurrent users (2 s think time) at p95 69 ms (NFR-03).
# Live WebSocket events reach every worker through PostgreSQL LISTEN/NOTIFY.
param([int]$Workers = 4, [int]$Port = 8080)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
& "$PSScriptRoot\db.ps1" start
$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.PrefixOrigin -in 'Dhcp','Manual' -and $_.IPAddress -notlike '169.*' } | Select-Object -First 1).IPAddress
Write-Host "API:  http://127.0.0.1:${Port}/docs   ($Workers worker processes)"
if ($ip) { Write-Host "LAN:  http://${ip}:${Port}   (use this in the Expo app / other laptops)" }
$env:IVVSP_WORKERS = "$Workers"
& "$root\yolo_env\Scripts\python.exe" -m uvicorn ivvsp.main:app --app-dir services/api --host 0.0.0.0 --port $Port --workers $Workers
