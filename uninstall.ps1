<#
.SYNOPSIS
    Remove PC Remote: stop it, stop it starting at login, remove the firewall rule.
.PARAMETER Purge
    Also delete config.json (your PIN) and the logs folder.
#>
param([switch]$Purge)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$RuleName = 'PC Remote'
$ShortcutPath = Join-Path ([Environment]::GetFolderPath('Startup')) 'PC Remote.lnk'
$RunScript = Join-Path $Root 'run.pyw'

Write-Host '==> Stopping PC Remote' -ForegroundColor Cyan
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -like "*$RunScript*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

Write-Host '==> Removing the login shortcut' -ForegroundColor Cyan
if (Test-Path $ShortcutPath) { Remove-Item $ShortcutPath -Force }

if (Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue) {
    Write-Host '==> Removing the firewall rule (Windows will ask for admin permission)' -ForegroundColor Cyan
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes("Remove-NetFirewallRule -DisplayName '$RuleName'"))
    try {
        Start-Process powershell.exe -Verb RunAs -Wait -WindowStyle Hidden `
            -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $encoded
    } catch {
        Write-Warning "Admin permission was declined; the firewall rule '$RuleName' is still there."
    }
}

if ($Purge) {
    Write-Host '==> Deleting config.json and logs' -ForegroundColor Cyan
    Remove-Item (Join-Path $Root 'config.json') -Force -ErrorAction SilentlyContinue
    Remove-Item (Join-Path $Root 'logs') -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host 'PC Remote removed.' -ForegroundColor Green
