# Start PostgreSQL (if needed) and the IVVSP API on all interfaces, port 8080.
# Usage:  powershell -ExecutionPolicy Bypass -File infra\start_api.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
& "$PSScriptRoot\db.ps1" start
$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.PrefixOrigin -in 'Dhcp','Manual' -and $_.IPAddress -notlike '169.*' } | Select-Object -First 1).IPAddress
Write-Host "API:  http://127.0.0.1:8080/docs"
if ($ip) { Write-Host "LAN:  http://${ip}:8080   (use this in the Expo app / other laptops)" }
& "$root\yolo_env\Scripts\python.exe" -m uvicorn ivvsp.main:app --app-dir services/api --host 0.0.0.0 --port 8080
