# Startet/stoppt alle Services NICHT-BLOCKIEREND (Windows / PowerShell).
#
#   ./start.ps1            -> startet alles im Hintergrund, Terminal bleibt frei
#   ./start.ps1 -Status    -> zeigt, welche Services laufen
#   ./start.ps1 -Stop      -> beendet alle Services
#   ./start.ps1 -Windows   -> startet in sichtbaren Fenstern (Logs live sehen)
#
# Logs liegen in ./logs/<service>.log
# (ASCII-only gehalten, da Windows PowerShell 5.1 .ps1 ohne BOM als cp1252 liest)

param([switch]$Stop, [switch]$Status, [switch]$Windows)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $root
$env:PYTHONUTF8 = "1"

$Services = @(
    @{ Name = "agent2-flug";         File = "server2.py"; Port = 9002 },
    @{ Name = "agent3-hotel";        File = "server3.py"; Port = 9003 },
    @{ Name = "agent4-mietwagen";    File = "server4.py"; Port = 9004 },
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
    if (-not $procs) { Write-Host "Keine Services aktiv."; return }
    $procs | ForEach-Object {
        try {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop
            Write-Host "gestoppt PID $($_.ProcessId)"
        } catch {}
    }
    Write-Host "Alle Services gestoppt."
    return
}

# --- Start ---
if (Get-SvcProcs) {
    Write-Host "Services laufen bereits. Erst './start.ps1 -Stop' ausfuehren." -ForegroundColor Yellow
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

Write-Host "Starte Agenten 2-5 (9002-9005)..." -ForegroundColor Green
Start-Svc $Services[0]; Start-Svc $Services[1]
Start-Svc $Services[2]; Start-Svc $Services[3]
Write-Host "Warte 8s bis die Agenten bereit sind..." -ForegroundColor Yellow
Start-Sleep -Seconds 8

Write-Host "Starte Orchestrator (9001)..." -ForegroundColor Green
Start-Svc $Services[4]
Start-Sleep -Seconds 4

Write-Host "Starte Client Web-UI (8000)..." -ForegroundColor Green
Start-Svc $Services[5]

Write-Host ""
Write-Host "Fertig - Terminal ist wieder frei." -ForegroundColor Cyan
Write-Host "Web-UI:   http://localhost:8000"
Write-Host "Status:   ./start.ps1 -Status"
Write-Host "Stoppen:  ./start.ps1 -Stop"
Write-Host "Logs:     ./logs/*.log"
