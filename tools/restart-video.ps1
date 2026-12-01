$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

try {
    $projectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    Set-Location -LiteralPath $projectRoot
    $pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $pythonPath)) {
        throw 'Run PREPARE-VIDEO.cmd first.'
    }
    $serverPort = 8001
    $settingsPath = Join-Path $projectRoot 'settings.json'
    if (Test-Path -LiteralPath $settingsPath) {
        $settings = Get-Content -LiteralPath $settingsPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($null -ne $settings.app.port) { $serverPort = [int]$settings.app.port }
    }
    if ($serverPort -lt 1 -or $serverPort -gt 65535) { throw 'Invalid app.port in settings.json.' }
    $address = "http://127.0.0.1:$serverPort"
    $running = $null
    try { $running = Invoke-RestMethod -Uri "$address/api/video/status" -TimeoutSec 3 } catch {}
    $listeners = @(Get-NetTCPConnection -LocalPort $serverPort -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -gt 0 -and $null -eq $running) {
        throw "Port $serverPort is occupied by an unrecognized server. It was not stopped."
    }
    if ($null -ne $running) {
        $rendererPath = Join-Path $projectRoot 'video'
        $sha = [System.Security.Cryptography.SHA256]::Create()
        try {
            $hash = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($rendererPath))
            $expectedProject = ([BitConverter]::ToString($hash)).Replace('-', '').ToLowerInvariant().Substring(0, 16)
        } finally { $sha.Dispose() }
        if ($running.project -ne $expectedProject) {
            throw "Port $serverPort belongs to another project. It was not stopped."
        }
        if ($running.busy) { throw 'A video job is running. Wait for completion before restarting.' }
        if ($listeners.Count -eq 0) { throw 'Cannot identify the server process. Close its console and try again.' }
        foreach ($serverProcessId in @($listeners.OwningProcess | Select-Object -Unique)) {
            Write-Host "Stopping Zapis server (PID $serverProcessId)..."
            Stop-Process -Id $serverProcessId -ErrorAction Stop
        }
        $deadline = (Get-Date).AddSeconds(10)
        do {
            $remaining = @(Get-NetTCPConnection -LocalPort $serverPort -State Listen -ErrorAction SilentlyContinue)
            if ($remaining.Count -eq 0) { break }
            Start-Sleep -Milliseconds 250
        } while ((Get-Date) -lt $deadline)
        if ($remaining.Count -gt 0) { throw "Port $serverPort is still occupied." }
    }
    Write-Host "Starting Zapis: $address/#video"
    & $pythonPath -m backend.marketing.launch
    exit $LASTEXITCODE
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
