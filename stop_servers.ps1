# FieldOS Stop Script
# This stops both the Main API (Port 5000) and AI Inference (Port 5001)

$MainPort = 5000
$AiPort   = 5001

Write-Host "==================================================" -ForegroundColor Cyan
Write-Host "       === FIELD OS PROCESS SHUTDOWN ===          " -ForegroundColor Red
Write-Host "==================================================" -ForegroundColor Cyan

function Stop-ProcessOnPort {
    param(
        [int]$Port
    )
    $connections = Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue
    if ($connections) {
        foreach ($conn in $connections) {
            $procId = $conn.OwningProcess
            if ($procId -and $procId -gt 0) {
                $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
                if ($proc) {
                    Write-Host "Stopping process '$($proc.Name)' (PID: $procId) on port $Port..." -ForegroundColor Yellow
                    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
                    Start-Sleep -Milliseconds 500
                }
            }
        }
    }
}

Write-Host "Cleaning up process bindings..." -ForegroundColor Cyan
Stop-ProcessOnPort -Port $MainPort
Stop-ProcessOnPort -Port $AiPort
Write-Host "[OK] Both ports cleared. FieldOS is offline." -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Cyan
