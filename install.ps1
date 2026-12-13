<#
.SYNOPSIS
    Install PC Remote: choose a PIN, start it now and at every login,
    and let phones on your home network reach it.
.PARAMETER ResetPin
    Ask for a new PIN even if one is already set.
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\install.ps1
#>
param([switch]$ResetPin)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$RuleName = 'PC Remote'
$ShortcutPath = Join-Path ([Environment]::GetFolderPath('Startup')) 'PC Remote.lnk'
$RunScript = Join-Path $Root 'run.pyw'

function Step($text) { Write-Host "==> $text" -ForegroundColor Cyan }

# --- Python ---------------------------------------------------------------
Step 'Finding Python'
$python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (-not $python -or $python -like '*\WindowsApps\*') {
    throw 'Python was not found. Install Python 3.9 or newer from python.org, then run this again.'
}
$version = & $python -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$version -lt [version]'3.9') { throw "Python $version is too old; 3.9 or newer is needed." }
$pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
if (-not (Test-Path $pythonw)) { throw "pythonw.exe not found next to $python." }
Write-Host "    $python ($version)"

# --- Packages for plugins ---------------------------------------------------------
Step 'Installing extra packages (Pillow, for the screen view)'
$ErrorActionPreference = 'Continue'   # pip writes notices to stderr; don't treat them as failures
& $python -m pip --version *> $null
if ($LASTEXITCODE -ne 0) { & $python -m ensurepip --upgrade *> $null }
& $python -m pip install -r (Join-Path $Root 'requirements.txt') --disable-pip-version-check -q
$pipOk = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = 'Stop'
if (-not $pipOk) {
    Write-Warning 'Could not install Pillow. Everything works except the screen view. Check the internet connection and run install.ps1 again.'
}

# --- PIN ------------------------------------------------------------------
Push-Location $Root
try {
    $cfg = & $python -c "from pcremote.config import load_config; c = load_config('config.json'); print(c.port, bool(c.pin_hash))"
    $port, $hasPin = $cfg -split ' '
    $port = [int]$port
    if ($ResetPin -or $hasPin -ne 'True') {
        Step 'Choose a PIN (you will type it on your phone)'
        & $python -m pcremote set-pin
        if ($LASTEXITCODE -ne 0) { throw 'No PIN was set, so nothing was installed.' }
    }
} finally { Pop-Location }

# --- Start at login ---------------------------------------------------------
Step 'Starting PC Remote at every login'
$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut($ShortcutPath)
$lnk.TargetPath = $pythonw
$lnk.Arguments = "`"$RunScript`""
$lnk.WorkingDirectory = $Root
$lnk.Description = 'PC Remote'
$lnk.Save()
Write-Host "    $ShortcutPath"

# --- Firewall ---------------------------------------------------------------
Step "Allowing phones on your home (Private) network to reach port $port"
$rule = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
$ruleOk = $false
if ($rule) {
    $portFilter = $rule | Get-NetFirewallPortFilter
    $appFilter = $rule | Get-NetFirewallApplicationFilter
    $ruleOk = ($portFilter.LocalPort -eq "$port") -and ($appFilter.Program -eq $pythonw) -and ($rule.Profile -eq 'Private')
}
if ($ruleOk) {
    Write-Host '    Firewall rule already in place.'
} else {
    Write-Host '    Windows will ask for admin permission once. Click Yes.' -ForegroundColor Yellow
    $cmd = "Remove-NetFirewallRule -DisplayName '$RuleName' -ErrorAction SilentlyContinue; " +
           "New-NetFirewallRule -DisplayName '$RuleName' -Description 'Lets your phone reach PC Remote on the home network.' " +
           "-Direction Inbound -Action Allow -Protocol TCP -LocalPort $port -Program '$pythonw' -Profile Private | Out-Null"
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($cmd))
    try {
        Start-Process powershell.exe -Verb RunAs -Wait -WindowStyle Hidden `
            -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $encoded
    } catch {
        Write-Warning 'Admin permission was declined, so your phone cannot connect yet. Run install.ps1 again to fix it.'
    }
}
$blocking = Get-NetFirewallApplicationFilter -Program $pythonw -ErrorAction SilentlyContinue |
    Get-NetFirewallRule | Where-Object { $_.Enabled -eq 'True' -and $_.Action -eq 'Block' -and $_.Direction -eq 'Inbound' -and $_.Profile -match 'Private|Any' }
if ($blocking) {
    Write-Warning ("Another firewall rule blocks pythonw.exe on Private networks and will stop your phone: " +
        (($blocking | ForEach-Object { $_.DisplayName }) -join ', ') + ". Remove it in 'Windows Defender Firewall with Advanced Security'.")
}

# --- (Re)start ----------------------------------------------------------------
Step 'Starting PC Remote now'
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -like "*$RunScript*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Milliseconds 500
Start-Process -FilePath $pythonw -ArgumentList "`"$RunScript`"" -WorkingDirectory $Root

$up = $false
for ($i = 0; $i -lt 20 -and -not $up; $i++) {
    Start-Sleep -Milliseconds 500
    try { $up = (Invoke-WebRequest "http://127.0.0.1:$port/" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch {}
}
if (-not $up) { throw "PC Remote did not start. See $Root\logs\pcremote.log" }

$ips = Get-NetConnectionProfile | Where-Object NetworkCategory -eq 'Private' | ForEach-Object {
    Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $_.InterfaceIndex -ErrorAction SilentlyContinue
} | Select-Object -ExpandProperty IPAddress

Write-Host ''
Write-Host 'PC Remote is running.' -ForegroundColor Green
Write-Host 'On your phone (same Wi-Fi), open:'
foreach ($ip in $ips) { Write-Host "    http://${ip}:$port" -ForegroundColor Green }
Write-Host "Then use your browser's 'Add to Home screen' to get an app icon."
