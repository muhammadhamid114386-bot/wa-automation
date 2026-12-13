param([switch]$Gateway = $true)
$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$env:TEMP = 'D:\Codex\temp'
$env:TMP = $env:TEMP
$env:npm_config_cache = 'D:\Codex\npm-cache'
$env:PIP_CACHE_DIR = 'D:\Codex\pip-cache'
$env:DISABLE_VISUAL_EDITS = 'true'
$env:PATH = 'D:\Codex\tools\mingit\cmd;' + $env:PATH
$logs = Join-Path $projectRoot 'local\logs'
New-Item -ItemType Directory -Force $logs | Out-Null
function Start-LocalService($name, $port, $exe, $arguments, $directory) {
    if ([System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains $port) {
        Write-Host "$name already listening on port $port"
        return
    }
    $process = Start-Process -FilePath $exe -ArgumentList $arguments -WorkingDirectory $directory -WindowStyle Hidden -RedirectStandardOutput "$logs\$name.out.log" -RedirectStandardError "$logs\$name.err.log" -PassThru
    $process.Id | Set-Content "$logs\$name.pid"
    Write-Host "Started $name (PID $($process.Id))"
}
Start-LocalService 'mongodb' 27017 'D:\Codex\tools\mongodb\mongodb-win32-x86_64-windows-8.0.12\bin\mongod.exe' @('--dbpath', "$projectRoot\local\mongodb", '--bind_ip', '127.0.0.1', '--port', '27017', '--logpath', "$logs\mongodb.log") $projectRoot
Start-LocalService 'backend' 8001 'D:\Codex\tools\whatsapp-venv\Scripts\python.exe' @('-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', '8001', '--no-access-log') "$projectRoot\backend"
if ($Gateway) { Start-LocalService 'gateway' 3001 'C:\Program Files\nodejs\node.exe' @('index.js') "$projectRoot\whatsapp-gateway" }
Start-LocalService 'frontend' 3000 'C:\Program Files\nodejs\node.exe' @('node_modules\vite\bin\vite.js', '--host', '127.0.0.1') "$projectRoot\frontend"
Write-Host 'Open http://localhost:3000 after the services finish starting.'
