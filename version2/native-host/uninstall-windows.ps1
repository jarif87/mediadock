$ErrorActionPreference = "SilentlyContinue"
$RegistryPaths = @(
  "HKCU:\Software\Google\Chrome\NativeMessagingHosts\com.nikaorvion.mediadock",
  "HKCU:\Software\Microsoft\Edge\NativeMessagingHosts\com.nikaorvion.mediadock",
  "HKCU:\Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\com.nikaorvion.mediadock",
  "HKCU:\Software\Vivaldi\NativeMessagingHosts\com.nikaorvion.mediadock",
  "HKCU:\Software\Opera Software\NativeMessagingHosts\com.nikaorvion.mediadock",
  "HKCU:\Software\Chromium\NativeMessagingHosts\com.nikaorvion.mediadock"
)
foreach ($RegistryPath in $RegistryPaths) { Remove-Item -Path $RegistryPath -Recurse -Force }
Remove-Item (Join-Path $env:LOCALAPPDATA "Programs\MediaDock") -Recurse -Force
Remove-Item (Join-Path $env:LOCALAPPDATA "MediaDock\NativeMessagingHosts") -Recurse -Force
Write-Host "MediaDock native helper registrations and installed helper files removed."
