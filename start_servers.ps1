# FieldOS Startup Script
# This starts both the Main API (Port 5000) and AI Inference (Port 5001)

$MainPort = 5000
$AiPort   = 5001

Write-Host "--- FieldOS Process Manager ---" -ForegroundColor Cyan

# 1. Kill old processes
Write-Host "Cleaning up existing FieldOS processes..."
Stop-Process -Name "python" -ErrorAction SilentlyContinue

# 2. Start Inference Server (Port 5001)
Write-Host "Starting AI Inference Server on port $AiPort..." -ForegroundColor Yellow
Start-Process python -ArgumentList "backend/server.py" -WindowStyle Normal

# 3. Wait for AI server to be ready
Write-Host "Waiting for AI server health check..."
$maxRetries = 10
$retryCount = 0
while ($retryCount -lt $maxRetries) {
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost:$AiPort/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) {
            Write-Host "✅ AI Server Ready" -ForegroundColor Green
            break
        }
    } catch {
        $retryCount++
        Write-Host "AI server starting... ($retryCount/$maxRetries)"
        Start-Sleep -Seconds 1
    }
}

# 4. Start Main OS API (Port 5000)
Write-Host "Starting Main FieldOS API on port $MainPort..." -ForegroundColor Yellow
Start-Process python -ArgumentList "backend/main.py" -WindowStyle Normal

# 5. Wait for Main API to be ready
Write-Host "Waiting for Main API health check..."
$retryCount = 0
while ($retryCount -lt $maxRetries) {
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost:$MainPort/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) {
            Write-Host "✅ Main API Ready" -ForegroundColor Green
            break
        }
    } catch {
        $retryCount++
        Write-Host "Main API starting... ($retryCount/$maxRetries)"
        Start-Sleep -Seconds 2
    }
}

Write-Host "`n--- SYSTEM READY ---" -ForegroundColor Green
Write-Host "Main UI: open index.html in your browser"
Write-Host "API Health: http://localhost:$MainPort/health"
Write-Host "AI Health: http://localhost:$AiPort/health"
Write-Host "`nLeave these windows open while using FieldOS."
