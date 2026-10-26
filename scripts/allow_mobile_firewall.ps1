# Lets phones on the shop Wi-Fi reach the system (D18). Run once; Windows asks
# for administrator rights. Opens the app's port for Private networks only
# (the shop Wi-Fi), never for Public ones (cafes, hotspots).
#
#   C:\RMS\Allow Phones (run once).cmd      (made by install_production.ps1)
#   .\scripts\allow_mobile_firewall.ps1
#
# Ports: 80 (address without a number), 8765 (the app's fallback port), and 443 / 8443
# (https, needed by the live camera scanner, D22). Running it again replaces the rule.

param([int[]] $Port = @(80, 8765, 443, 8443))

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal $identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Start-Process powershell -Verb RunAs -ArgumentList @(
        "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "& '$PSCommandPath' -Port $($Port -join ',')"
    )
    return
}

$name = "Retail Management System - phones on shop Wi-Fi"
Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $name -Direction Inbound -Action Allow -Protocol TCP `
    -LocalPort $Port -Profile Private | Out-Null

Write-Host "Done: phones on a Private Wi-Fi network can now open port(s) $($Port -join ', ')."
Write-Host "If this computer's Wi-Fi is set to Public, change it to Private in Settings > Network & internet."
Read-Host "Press Enter to close"
