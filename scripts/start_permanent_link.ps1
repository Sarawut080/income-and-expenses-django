param(
    [string]$Domain = "",
    [int]$Port = 0
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

# Load NGROK_DOMAIN and optional NGROK_PORT from .env if not passed via parameters
$EnvPath = Join-Path $ProjectRoot ".env"
if (Test-Path $EnvPath) {
    Get-Content $EnvPath | ForEach-Object {
        if (-not $Domain -and $_ -match '^\s*NGROK_DOMAIN\s*=\s*(.+?)\s*$') {
            $Domain = $matches[1].Trim().Trim('"').Trim("'")
        }
        if ($Port -le 0 -and $_ -match '^\s*NGROK_PORT\s*=\s*(\d+)\s*$') {
            $Port = [int]$matches[1]
        }
    }
}
if ($Port -le 0) {
    $Port = 8002
}

$Domain = $Domain -replace '^https?://', ''
$Domain = $Domain.TrimEnd('/')

if (-not $Domain) {
    Write-Error "NGROK_DOMAIN is not set. Add NGROK_DOMAIN=your-domain.ngrok-free.dev to .env or pass -Domain."
    exit 1
}

# Locate ngrok executable (include WinGet Links and Packages fallbacks for fresh installs)
$NgrokCmd = Get-Command ngrok -ErrorAction SilentlyContinue
if ($NgrokCmd) {
    $NgrokExe = $NgrokCmd.Source
} else {
    $WingetLink = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\ngrok.exe"
    $WingetPkg = Get-ChildItem (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages") `
        -Filter "ngrok.exe" -Recurse -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty FullName
    if (Test-Path $WingetLink) {
        $NgrokExe = $WingetLink
    } elseif ($WingetPkg) {
        $NgrokExe = $WingetPkg
    } else {
        Write-Error "ngrok not found. Install it with: winget install --id Ngrok.Ngrok --exact"
        exit 1
    }
}

# Verify ngrok config exists (check both LocalAppData and legacy AppData/HOME paths)
$NgrokConfigCandidates = @(
    (Join-Path $env:LOCALAPPDATA "ngrok\ngrok.yml"),
    (Join-Path $env:USERPROFILE ".config\ngrok\ngrok.yml"),
    (Join-Path $env:USERPROFILE ".ngrok2\ngrok.yml")
)
$NgrokConfigFound = $NgrokConfigCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $NgrokConfigFound) {
    Write-Warning "ngrok authtoken config not found."
    Write-Host "Run this once with your token from https://dashboard.ngrok.com/get-started/your-authtoken :" -ForegroundColor Yellow
    Write-Host "  `"$NgrokExe`" config add-authtoken <YOUR_AUTHTOKEN>" -ForegroundColor Cyan
    exit 1
}

$DjangoProcess = $null
$PortInUse = $false

try {
    $Tcp = New-Object System.Net.Sockets.TcpClient
    $Tcp.Connect("127.0.0.1", $Port)
    $Tcp.Close()
    $PortInUse = $true
} catch {
    $PortInUse = $false
}

try {
    if ($PortInUse) {
        Write-Host "Django server is already running on http://127.0.0.1:$Port" -ForegroundColor Green
    } else {
        Write-Host "Starting Django server on http://127.0.0.1:$Port ..." -ForegroundColor Cyan
        $DjangoProcess = Start-Process -FilePath "uv" `
            -ArgumentList "run", "python", "manage.py", "runserver", "127.0.0.1:$Port" `
            -WorkingDirectory $ProjectRoot `
            -NoNewWindow `
            -PassThru
        Start-Sleep -Seconds 2
    }

    Write-Host ""
    Write-Host "Permanent URL: https://$Domain" -ForegroundColor Green
    Write-Host "Press Ctrl+C to stop ngrok (and Django if started by this script)." -ForegroundColor Yellow
    Write-Host ""

    $HelpText = (& $NgrokExe http --help 2>&1) | Out-String
    if ($HelpText -match '--url\b') {
        & $NgrokExe http "--url=$Domain" $Port
    } else {
        & $NgrokExe http "--domain=$Domain" $Port
    }
} finally {
    if ($DjangoProcess -and -not $DjangoProcess.HasExited) {
        Write-Host "Stopping Django server (PID $($DjangoProcess.Id))..." -ForegroundColor Yellow
        & taskkill /PID $DjangoProcess.Id /T /F | Out-Null
    }
}
