# Starts/stops all services NON-BLOCKING (Windows / PowerShell).
#
#   ./start.ps1            -> start everything in background, terminal stays free
#   ./start.ps1 -Status    -> show which services are running
#   ./start.ps1 -Stop      -> stop all services
#   ./start.ps1 -Windows   -> start in visible windows (see logs live)
#
# Logs are in ./logs/<service>.log
# (kept ASCII-only, since Windows PowerShell 5.1 reads .ps1 without BOM as cp1252)

param([switch]$Stop, [switch]$Status, [switch]$Windows)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $root
$env:PYTHONUTF8 = "1"

$Services = @(
    @{ Name = "agent2-flight";       File = "server2.py"; Port = 9002 },
    @{ Name = "agent3-hotel";        File = "server3.py"; Port = 9003 },
    @{ Name = "agent4-car";          File = "server4.py"; Port = 9004 },
    @{ Name = "agent5-invoice";      File = "server5.py"; Port = 9005 },
    @{ Name = "agent1-orchestrator"; File = "server1.py"; Port = 9001 },
    @{ Name = "client-webui";        File = "client.py";  Port = 8000 }
)

function Get-SvcProcs {
    Get-CimInstance Win32_Process | Where-Object {
        ($_.Name -eq 'python.exe' -or $_.Name -eq 'uv.exe') -and
        $_.CommandLine -match '(server[1-5]|client)\.py'
    }
}

if ($Status) {
    foreach ($s in $Services) {
        $up = $null -ne (Get-NetTCPConnection -State Listen -LocalPort $s.Port -ErrorAction SilentlyContinue)
        $tag = if ($up) { "[ UP ]" } else { "[DOWN]" }
        Write-Host ("{0}  {1,-20} :{2}" -f $tag, $s.Name, $s.Port)
    }
    return
}

if ($Stop) {
    $procs = Get-SvcProcs
    if (-not $procs) { Write-Host "No services running."; return }
    $procs | ForEach-Object {
        try {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop
            Write-Host "stopped PID $($_.ProcessId)"
        } catch {}
    }
    Write-Host "All services stopped."
    return
}

# --- Start ---
if (Get-SvcProcs) {
    Write-Host "Services are already running. Run './start.ps1 -Stop' first." -ForegroundColor Yellow
    return
}

New-Item -ItemType Directory -Force -Path "$root\logs" | Out-Null

function Start-Svc($svc) {
    if ($Windows) {
        Start-Process -FilePath "powershell" -WorkingDirectory $root -ArgumentList @(
            "-NoExit", "-Command",
            "`$host.UI.RawUI.WindowTitle='$($svc.Name)'; `$env:PYTHONUTF8='1'; uv run python $($svc.File)"
        ) | Out-Null
    } else {
        Start-Process -FilePath "uv" -WorkingDirectory $root `
            -ArgumentList @("run", "python", $svc.File) `
            -WindowStyle Hidden `
            -RedirectStandardOutput "$root\logs\$($svc.Name).log" `
            -RedirectStandardError  "$root\logs\$($svc.Name).err.log" | Out-Null
    }
}

Write-Host "Starting agents 2-5 (9002-9005)..." -ForegroundColor Green
Start-Svc $Services[0]; Start-Svc $Services[1]
Start-Svc $Services[2]; Start-Svc $Services[3]
Write-Host "Waiting 8s for the agents to be ready..." -ForegroundColor Yellow
Start-Sleep -Seconds 8

Write-Host "Starting orchestrator (9001)..." -ForegroundColor Green
Start-Svc $Services[4]
Start-Sleep -Seconds 4

Write-Host "Starting client web UI (8000)..." -ForegroundColor Green
Start-Svc $Services[5]

Write-Host ""
Write-Host "Done - terminal is free again." -ForegroundColor Cyan
Write-Host "Web UI:  http://localhost:8000"
Write-Host "Status:  ./start.ps1 -Status"
Write-Host "Stop:    ./start.ps1 -Stop"
Write-Host "Logs:    ./logs/*.log"
