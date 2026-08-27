# Allow inbound connections to the Outlook Service Ticket web UI on port 8000.
# MUST run PowerShell as Administrator (same pattern as Daily Report Compare).
#
# Usage:
#   Right-click PowerShell -> Run as administrator
#   cd "...\Outlook Service Ticket Integration"
#   .\allow_lan_access.ps1

$ErrorActionPreference = "Stop"

$Port = 8000
$ruleName = "Outlook Service Ticket Integration (Web $Port)"

# Require elevation
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host ""
    Write-Host "Access denied - this script must run as Administrator." -ForegroundColor Red
    Write-Host ""
    Write-Host "1. Close this window."
    Write-Host "2. Right-click PowerShell -> Run as administrator"
    Write-Host "3. cd to this folder, then run: .\allow_lan_access.ps1"
    Write-Host ""
    exit 1
}

try {
    $existing = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
    if ($existing) {
        Write-Host "Firewall rule already exists: $ruleName" -ForegroundColor Green
    } else {
        New-NetFirewallRule `
            -DisplayName $ruleName `
            -Direction Inbound `
            -Protocol TCP `
            -LocalPort $Port `
            -Action Allow `
            -Profile Private,Domain | Out-Null
        Write-Host "Firewall rule created: $ruleName" -ForegroundColor Green
    }
}
catch {
    Write-Host ""
    Write-Host "FAILED to create firewall rule." -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ""
    exit 1
}

Write-Host ""
Write-Host "From another device on the same network, open:"
Write-Host "  http://<this-pc-ip>:$Port"
Write-Host ""
Write-Host "Find this PC IP with: ipconfig"
Write-Host "Then start the web server with: .\start_web.bat"
Write-Host "  (choose option 2 for LAN, or run: .\start_web.bat lan)"
Write-Host ""
Write-Host "Note: This app has no login. Only allow trusted devices on your private network."
