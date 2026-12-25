$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "Backend virtual environment not found. Follow the setup guide to create it and install backend requirements."
}
if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    throw "Frontend dependencies are missing. Run 'npm install' from the frontend folder first."
}

function Test-LocalPort {
    param([int]$Port)

    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $client.Connect("127.0.0.1", $Port)
        return $true
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

if (Test-LocalPort 8000) {
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 3
    } catch {
        throw "Port 8000 is occupied, but the Krikbuzz API health check failed. Stop the other service or configure the API port."
    }
    if ($health.status -ne "ok") {
        throw "A service is listening on port 8000, but it is not the Krikbuzz API."
    }
    Write-Host "API health check passed on port 8000."
} else {
    Start-Process -FilePath $python -WorkingDirectory $backend -ArgumentList @(
        "-m", "uvicorn", "app.main:app", "--reload", "--host", "127.0.0.1", "--port", "8000"
    ) | Out-Null
    $apiReady = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
            if ($health.status -eq "ok") {
                $apiReady = $true
                break
            }
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    if (-not $apiReady) {
        throw "The API did not become healthy. Check the API terminal for startup errors."
    }
    Write-Host "API health check passed on port 8000."
}

if (Test-LocalPort 5173) {
    Write-Host "Frontend already responds on port 5173."
} else {
    Start-Process -FilePath $env:ComSpec -WorkingDirectory $frontend -ArgumentList @(
        "/c", "npm.cmd", "run", "dev"
    ) | Out-Null
    Write-Host "Started the frontend in a new terminal."
}

Write-Host "Open http://localhost:5173 after both terminals report ready."
