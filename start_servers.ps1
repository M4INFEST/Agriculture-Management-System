# FieldOS Startup Script
# This starts both the Main API (Port 5000) and AI Inference (Port 5001)

$MainPort = 5000
$AiPort   = 5001
$PythonPath = "$PSScriptRoot\fieldos_env\Scripts\python.exe"

Write-Host "==================================================" -ForegroundColor Cyan
Write-Host "       === FIELD OS PROCESS ORCHESTRATOR ===       " -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Cyan

# Helper function to stop processes on specific ports to avoid killing unrelated Python tasks
function Stop-ProcessOnPort {
    param(
        [int]$Port
    )
    $connections = Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue
    if ($connections) {
        foreach ($conn in $connections) {
            $pid = $conn.OwningProcess
            if ($pid -and $pid -gt 0) {
                $proc = Get-Process -Id $pid -ErrorAction SilentlyContinue
                if ($proc) {
                    Write-Host "Stopping existing process '$($proc.Name)' (PID: $pid) on port $Port..." -ForegroundColor Yellow
                    Stop-Process -Id $pid -Force -ErrorAction SilentlyContinue
                    Start-Sleep -Milliseconds 800
                }
            }
        }
    }
}

# 1. Clean up existing processes holding our ports
Write-Host "[1/4] Cleaning up existing port bindings..." -ForegroundColor Cyan
Stop-ProcessOnPort -Port $MainPort
Stop-ProcessOnPort -Port $AiPort
Write-Host "[OK] Ports cleared" -ForegroundColor Green

# 2. Start Inference Server (Port 5001)
Write-Host "`n[2/4] Starting AI Inference Server on port $AiPort..." -ForegroundColor Cyan
if (!(Test-Path $PythonPath)) {
    Write-Error "Python executable not found at: $PythonPath"
    Exit
}

Start-Process $PythonPath -ArgumentList "$PSScriptRoot\backend\server.py" -WorkingDirectory "$PSScriptRoot\backend" -WindowStyle Normal

# 3. Wait for AI server to be ready
Write-Host "Waiting for AI server health check..." -ForegroundColor Gray
$maxRetries = 15
$retryCount = 0
$aiReady = $false
while ($retryCount -lt $maxRetries) {
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost:$AiPort/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) {
            Write-Host "[OK] AI Inference Server Ready!" -ForegroundColor Green
            $aiReady = $true
            break
        }
    } catch {
        $retryCount++
        Write-Host "   Waiting for AI server... ($retryCount/$maxRetries)" -ForegroundColor DarkGray
        Start-Sleep -Seconds 1
    }
}

if (!$aiReady) {
    Write-Host "[WARN] AI Server health check timed out, but proceeding to start Main API..." -ForegroundColor Yellow
}

# 4. Start Main OS API (Port 5000)
Write-Host "`n[3/4] Starting Main FieldOS API on port $MainPort..." -ForegroundColor Cyan
Start-Process $PythonPath -ArgumentList "$PSScriptRoot\backend\main1.py" -WorkingDirectory "$PSScriptRoot\backend" -WindowStyle Normal

# 5. Wait for Main API to be ready
Write-Host "Waiting for Main API health check..." -ForegroundColor Gray
$retryCount = 0
$mainReady = $false
while ($retryCount -lt $maxRetries) {
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost:$MainPort/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) {
            Write-Host "[OK] Main OS API Ready!" -ForegroundColor Green
            $mainReady = $true
            break
        }
    } catch {
        $retryCount++
        Write-Host "   Waiting for Main API... ($retryCount/$maxRetries)" -ForegroundColor DarkGray
        Start-Sleep -Seconds 2
    }
}

if (!$mainReady) {
    Write-Host "[WARN] Main API health check timed out." -ForegroundColor Yellow
}

# 6. Launch Web Interface
Write-Host "`n[4/4] Launching Web Interface..." -ForegroundColor Cyan
$IndexHtmlPath = "$PSScriptRoot\frontend\index.html"
$FileUrl = "file:///" + $IndexHtmlPath.Replace("\", "/")
if (Test-Path $IndexHtmlPath) {
    Start-Process $IndexHtmlPath
    Write-Host "[OK] Opened in default browser!" -ForegroundColor Green
} else {
    Write-Host "[WARN] frontend/index.html not found at $IndexHtmlPath" -ForegroundColor Yellow
}

Write-Host "`n==================================================" -ForegroundColor Green
Write-Host "               *** SYSTEM ONLINE ***              " -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green
Write-Host "CLICK LINK TO OPEN WEB UI DIRECTLY (Ctrl+Click):" -ForegroundColor Cyan
Write-Host "$FileUrl" -ForegroundColor Green
Write-Host "--------------------------------------------------" -ForegroundColor DarkGreen
Write-Host "API Health: http://localhost:$MainPort/health" -ForegroundColor Gray
Write-Host "AI Health:  http://localhost:$AiPort/health" -ForegroundColor Gray
Write-Host "==================================================" -ForegroundColor Green
Write-Host "Leave the spawned terminal windows open while using FieldOS." -ForegroundColor Yellow
