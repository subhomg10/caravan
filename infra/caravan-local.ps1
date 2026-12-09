[CmdletBinding()]
param([switch]$Stop, [switch]$NoBrowser, [switch]$StopDocker)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'apps\backend'
$web = Join-Path $root 'apps\frontend'
$stateDirectory = Join-Path $root '.caravan-local'
$stateFile = Join-Path $stateDirectory 'processes.json'
$composeFile = Join-Path $PSScriptRoot 'docker-compose.yml'
$apiUrl = 'http://127.0.0.1:8000'
$webUrl = 'http://localhost:3000'

function Invoke-Checked {
    param([string]$Command, [string[]]$Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed with exit code $LASTEXITCODE ($Command)." }
}

function Get-CaravanProcess {
    param($Entry)
    if (-not $Entry -or -not $Entry.pid -or -not $Entry.started) { return }
    $process = Get-Process -Id $Entry.pid -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().Ticks.ToString() -eq $Entry.started) { $process }
}

function Save-CaravanProcesses {
    param([object[]]$Entries)
    ConvertTo-Json -InputObject @{ services = $Entries } | Set-Content -LiteralPath $stateFile
}

function Stop-CaravanProcesses {
    param($Entries)
    foreach ($entry in @($Entries)) {
        $process = Get-CaravanProcess $entry
        if ($process) {
            & taskkill.exe /PID $process.Id /T /F | Out-Null
            if ($LASTEXITCODE -ne 0 -and (Get-CaravanProcess $entry)) {
                throw "Could not stop the Caravan process $($process.Id)."
            }
        }
    }
    if (Test-Path -LiteralPath $stateFile) { Remove-Item -LiteralPath $stateFile }
}

function Assert-PortAvailable {
    param([int]$Port)
    $listener = New-Object System.Net.Sockets.TcpListener ([System.Net.IPAddress]::Any, $Port)
    $listener.ExclusiveAddressUse = $true
    try { $listener.Start() }
    catch { throw "Port $Port is already in use or unavailable. Close the service using it before starting Caravan." }
    finally { $listener.Stop() }
}

function Wait-CaravanReady {
    param($Entry, [string]$Url)
    $deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $deadline) {
        if (-not (Get-CaravanProcess $Entry)) {
            throw "$($Entry.service) exited during startup. Check its logs in $stateDirectory."
        }
        try {
            $request = [System.Net.WebRequest]::Create($Url)
            $request.Timeout = 4000
            $response = $request.GetResponse()
            try { if ([int]$response.StatusCode -eq 200) { return } }
            finally { $response.Close() }
        } catch {}
        Start-Sleep -Milliseconds 300
    }
    throw "$($Entry.service) did not become ready. Check its logs in $stateDirectory."
}

function Start-CaravanService {
    param([string]$Service, [string]$Executable, [string[]]$Arguments, [string]$Directory)
    $process = Start-Process -FilePath $Executable -ArgumentList $Arguments -WorkingDirectory $Directory `
        -WindowStyle Hidden -RedirectStandardOutput (Join-Path $stateDirectory "$Service.log") `
        -RedirectStandardError (Join-Path $stateDirectory "$Service.error.log") -PassThru
    [pscustomobject]@{ service = $Service; pid = $process.Id; started = $process.StartTime.ToUniversalTime().Ticks.ToString() }
}

$lock = $null
$started = @()
try {
    New-Item -ItemType Directory -Path $stateDirectory -Force | Out-Null
    try {
        $lock = [System.IO.File]::Open((Join-Path $stateDirectory 'launcher.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    } catch {
        throw 'Another Caravan start or stop command is already running for this checkout.'
    }
    $previous = @()
    if (Test-Path -LiteralPath $stateFile) {
        $record = Get-Content -Raw -LiteralPath $stateFile | ConvertFrom-Json
        $previous = @($record.services)
    }
    if ($Stop) {
        Stop-CaravanProcesses $previous
        if ($StopDocker) { Invoke-Checked 'docker' @('compose', '-f', $composeFile, 'stop') }
        Write-Host 'Caravan services from this checkout have stopped.'
        exit 0
    }
    if (@($previous | Where-Object { Get-CaravanProcess $_ }).Count) {
        throw 'Caravan is already running from this checkout. Use STOP-CARAVAN.bat before restarting it.'
    }
    Assert-PortAvailable 8000
    Assert-PortAvailable 3000
    if (-not (Get-Command node.exe -ErrorAction SilentlyContinue) -or -not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
        throw 'Install Node.js 20.9 or newer with npm before running Caravan.'
    }
    Invoke-Checked 'node.exe' @('-e', 'const [a,b]=process.versions.node.split(String.fromCharCode(46)).map(Number);if(a<20||(a===20&&b<9))process.exit(1)')
    $python = 'python.exe'
    $pythonArgs = @()
    if (Get-Command py.exe -ErrorAction SilentlyContinue) { $python = 'py.exe'; $pythonArgs = @('-3') }
    if (-not (Get-Command $python -ErrorAction SilentlyContinue)) { throw 'Install Python 3.11 or newer before running Caravan.' }
    Invoke-Checked $python ($pythonArgs + @('-c', 'import sys; sys.exit(sys.version_info < (3, 11))'))
    foreach ($pair in @(
        @{ file = (Join-Path $root '.env'); sample = (Join-Path $root '.env.example') },
        @{ file = (Join-Path $web '.env.local'); sample = (Join-Path $web '.env.local.example') }
    )) {
        if (-not (Test-Path -LiteralPath $pair.file)) {
            Copy-Item -LiteralPath $pair.sample -Destination $pair.file
            Write-Host ("Created {0}. Configure provider credentials for live features." -f (Split-Path -Leaf $pair.file))
        }
    }

    if ($env:CARAVAN_USE_DOCKER -eq '1') {
        Invoke-Checked 'docker' @('compose', '-f', $composeFile, 'up', '-d', '--wait')
        $env:DATABASE_URL = 'postgresql+psycopg://caravan:caravan_dev_password@127.0.0.1:5432/caravan'
        $env:REDIS_URL = 'redis://127.0.0.1:6379/0'
    } else {
        $env:DATABASE_URL = 'sqlite:///./caravan_dev.db'
        $env:REDIS_URL = ''
    }

    $venv = Join-Path $backend '.venv'
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython)) { Invoke-Checked $python ($pythonArgs + @('-m', 'venv', $venv)) }
    $requirements = Join-Path $backend 'requirements.txt'
    $devRequirements = Join-Path $backend 'requirements-dev.txt'
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $requirementsHash = [Convert]::ToBase64String($sha.ComputeHash([IO.File]::ReadAllBytes($requirements))) +
            [Convert]::ToBase64String($sha.ComputeHash([IO.File]::ReadAllBytes($devRequirements)))
    } finally { $sha.Dispose() }
    $stamp = Join-Path $venv 'caravan-dependencies.txt'
    if (-not (Test-Path -LiteralPath $stamp) -or (Get-Content -LiteralPath $stamp) -ne $requirementsHash) {
        Invoke-Checked $venvPython @('-m', 'pip', 'install', '-r', $devRequirements)
        Set-Content -LiteralPath $stamp -Value $requirementsHash
    }
    Push-Location -LiteralPath $backend
    try { Invoke-Checked $venvPython @('-m', 'alembic', 'upgrade', 'head') }
    finally { Pop-Location }
    Push-Location -LiteralPath $web
    try {
        if (-not (Test-Path -LiteralPath 'node_modules\next\package.json') -or -not (Test-Path -LiteralPath 'node_modules\ogl\package.json')) {
            $installCommand = if (Test-Path -LiteralPath 'package-lock.json') { 'ci' } else { 'install' }
            Invoke-Checked 'npm.cmd' @($installCommand)
        }
    } finally { Pop-Location }

    $started += Start-CaravanService 'api' $venvPython @('-m', 'uvicorn', 'app.main:app', '--reload', '--host', '127.0.0.1', '--port', '8000') $backend
    Save-CaravanProcesses $started
    Wait-CaravanReady $started[0] "$apiUrl/api/v1/health/live"
    $started += Start-CaravanService 'web' $env:ComSpec @('/d', '/c', 'npm.cmd run dev') $web
    Save-CaravanProcesses $started
    Wait-CaravanReady $started[1] "$webUrl/plan"
    Write-Host "Caravan is ready at $webUrl. API documentation is at $apiUrl/docs."
    if (-not $NoBrowser) { Start-Process $webUrl }
} catch {
    if ($started.Count) { Stop-CaravanProcesses $started }
    Write-Host "[ERROR] $($_.Exception.Message)"
    exit 1
} finally {
    if ($lock) { $lock.Dispose() }
}
