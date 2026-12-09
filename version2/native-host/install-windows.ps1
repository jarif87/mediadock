$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$ExtensionId = "djeliikngionikioljhlpkniifmccikl"

function Refresh-Path {
  $UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
  $MachinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
  $env:Path = "$MachinePath;$UserPath"
  $WingetLinks = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links"
  if (Test-Path $WingetLinks) {
    $env:Path = "$WingetLinks;$env:Path"
    $CurrentUserPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($CurrentUserPath -notlike "*$WingetLinks*") { [Environment]::SetEnvironmentVariable("Path", "$WingetLinks;$CurrentUserPath", "User") }
  }
}

function Ensure-Package([string]$Id, [string]$Label) {
  Write-Host "Checking $Label..." -ForegroundColor Cyan
  $Listing = winget list --id $Id --exact --accept-source-agreements 2>$null | Out-String
  if ($Listing -match [regex]::Escape($Id)) {
    winget upgrade --id $Id --exact --silent --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { Write-Host "$Label is already installed or no update is available." }
  } else {
    winget install --id $Id --exact --silent --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw "Could not install $Label using winget. Install it manually and run this installer again." }
  }
  Refresh-Path
}

if (!(Get-Command winget -ErrorAction SilentlyContinue)) {
  throw "Windows Package Manager (winget) was not found. Install App Installer from Microsoft Store, then run this file again."
}

$PythonLauncher = Get-Command py -ErrorAction SilentlyContinue
$PythonReady = $false
if ($PythonLauncher) { & py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"; $PythonReady = ($LASTEXITCODE -eq 0) }
if (!$PythonReady) { Ensure-Package "Python.Python.3.12" "Python 3.12" }
Ensure-Package "DenoLand.Deno" "Deno JavaScript runtime"
Ensure-Package "Gyan.FFmpeg" "FFmpeg and ffprobe"
Refresh-Path

if (!(Get-Command ffmpeg -ErrorAction SilentlyContinue) -or !(Get-Command ffprobe -ErrorAction SilentlyContinue)) {
  $WingetPackages = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages"
  if (Test-Path $WingetPackages) {
    $FfmpegPath = Get-ChildItem $WingetPackages -Filter ffmpeg.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($FfmpegPath) {
      $env:Path = "$($FfmpegPath.DirectoryName);$env:Path"
      $CurrentUserPath = [Environment]::GetEnvironmentVariable("Path", "User")
      if ($CurrentUserPath -notlike "*$($FfmpegPath.DirectoryName)*") { [Environment]::SetEnvironmentVariable("Path", "$($FfmpegPath.DirectoryName);$CurrentUserPath", "User") }
    }
    $FfprobePath = Get-ChildItem $WingetPackages -Filter ffprobe.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($FfprobePath) {
      $env:Path = "$($FfprobePath.DirectoryName);$env:Path"
      $CurrentUserPath = [Environment]::GetEnvironmentVariable("Path", "User")
      if ($CurrentUserPath -notlike "*$($FfprobePath.DirectoryName)*") { [Environment]::SetEnvironmentVariable("Path", "$($FfprobePath.DirectoryName);$CurrentUserPath", "User") }
    }
  }
}

if (!(Get-Command py -ErrorAction SilentlyContinue)) { throw "Python launcher was not found after installation. Restart Windows and run this installer again." }
if (!(Get-Command deno -ErrorAction SilentlyContinue)) {
  $WingetPackages = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages"
  if (Test-Path $WingetPackages) {
    $DenoPath = Get-ChildItem $WingetPackages -Filter deno.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($DenoPath) {
      $env:Path = "$($DenoPath.DirectoryName);$env:Path"
      $CurrentUserPath = [Environment]::GetEnvironmentVariable("Path", "User")
      if ($CurrentUserPath -notlike "*$($DenoPath.DirectoryName)*") { [Environment]::SetEnvironmentVariable("Path", "$($DenoPath.DirectoryName);$CurrentUserPath", "User") }
    }
  }
}
if (!(Get-Command deno -ErrorAction SilentlyContinue)) { throw "Deno was installed but could not be located. Restart Windows and run this installer again." }
if (!(Get-Command ffmpeg -ErrorAction SilentlyContinue) -or !(Get-Command ffprobe -ErrorAction SilentlyContinue)) { throw "FFmpeg/ffprobe were installed but could not be located. Restart Windows and run this installer again." }

$BuiltHost = Join-Path $Root "dist\mediadock_host.exe"
if (Test-Path $BuiltHost) { Remove-Item $BuiltHost -Force }
Write-Host "Building the current MediaDock extraction engine..." -ForegroundColor Cyan
& "$Root\build-host.ps1"
if (!(Test-Path $BuiltHost)) { throw "The MediaDock helper executable was not created. Check the build output above." }

$InstallDirectory = Join-Path $env:LOCALAPPDATA "Programs\MediaDock"
$ManifestDirectory = Join-Path $env:LOCALAPPDATA "MediaDock\NativeMessagingHosts"
New-Item -ItemType Directory -Force -Path $InstallDirectory | Out-Null
New-Item -ItemType Directory -Force -Path $ManifestDirectory | Out-Null

# Keep one stable helper path. Re-running the installer updates this file
# instead of generating a new timestamped EXE and leaving orphaned copies.
$InstalledHost = Join-Path $InstallDirectory "mediadock_host.exe"
Copy-Item -LiteralPath $BuiltHost -Destination $InstalledHost -Force -ErrorAction Stop
Get-ChildItem -LiteralPath $InstallDirectory -Filter "mediadock_host_1_0_0_*.exe" -File -ErrorAction SilentlyContinue |
  Remove-Item -Force -ErrorAction SilentlyContinue

$ManifestPath = Join-Path $ManifestDirectory "com.nikaorvion.mediadock.json"
$Manifest = @{
  name = "com.nikaorvion.mediadock"
  description = "MediaDock local media extraction helper"
  path = $InstalledHost
  type = "stdio"
  allowed_origins = @("chrome-extension://$ExtensionId/")
} | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText($ManifestPath, $Manifest, [System.Text.UTF8Encoding]::new($false))

$RegistryEntries = @(
  @{ Browser = "Chrome"; Path = "Software\Google\Chrome\NativeMessagingHosts\com.nikaorvion.mediadock" },
  @{ Browser = "Edge"; Path = "Software\Microsoft\Edge\NativeMessagingHosts\com.nikaorvion.mediadock" },
  @{ Browser = "Brave"; Path = "Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\com.nikaorvion.mediadock" },
  @{ Browser = "Vivaldi"; Path = "Software\Vivaldi\NativeMessagingHosts\com.nikaorvion.mediadock" },
  @{ Browser = "Opera"; Path = "Software\Opera Software\NativeMessagingHosts\com.nikaorvion.mediadock" },
  @{ Browser = "Chromium"; Path = "Software\Chromium\NativeMessagingHosts\com.nikaorvion.mediadock" }
)
$RegisteredBrowsers = @()
$RegistryFailures = @()
foreach ($Entry in $RegistryEntries) {
  $RegistryKey = $null
  try {
    $RegistryKey = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($Entry.Path)
    if ($null -eq $RegistryKey) { throw "Windows did not create the current-user registry key." }
    $RegistryKey.SetValue([string]::Empty, $ManifestPath, [Microsoft.Win32.RegistryValueKind]::String)
    $RegistryKey.Flush()
    $RegistryKey.Dispose()
    $RegistryKey = $null

    $VerifyKey = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($Entry.Path, $false)
    if ($null -eq $VerifyKey) { throw "The registry key could not be reopened for verification." }
    try {
      $RegisteredManifest = [string]$VerifyKey.GetValue([string]::Empty, "")
      if ($RegisteredManifest -ne $ManifestPath) { throw "The registered manifest path did not match the installed manifest." }
    } finally {
      $VerifyKey.Dispose()
    }

    $RegisteredBrowsers += $Entry.Browser
    Write-Host "Registered Native Messaging host for $($Entry.Browser)." -ForegroundColor Green
  } catch {
    $RegistryFailures += "$($Entry.Browser): $($_.Exception.Message)"
    Write-Warning "Could not register the Native Messaging host for $($Entry.Browser): $($_.Exception.Message)"
  } finally {
    if ($null -ne $RegistryKey) { $RegistryKey.Dispose() }
  }
}
if ($RegisteredBrowsers.Count -eq 0) {
  throw "Native Messaging registration failed for every supported browser. $($RegistryFailures -join '; ')"
}

$DenoVersion = (& deno --version | Select-Object -First 1)
$FfmpegVersion = (& ffmpeg -version | Select-Object -First 1)
Write-Host ""
Write-Host "MediaDock helper installed successfully." -ForegroundColor Green
Write-Host "Deno: $DenoVersion"
Write-Host "FFmpeg: $FfmpegVersion"
$RegisteredBrowserSummary = $RegisteredBrowsers -join ", "
Write-Host "Registered for: $RegisteredBrowserSummary." -ForegroundColor Green
if ($RegistryFailures.Count -gt 0) {
  $RegistryFailureSummary = $RegistryFailures -join "; "
  Write-Warning "Some browsers could not be registered: $RegistryFailureSummary"
}
Write-Host "Next: restart your browser. The extension folder must remain where you extracted it."
Write-Host "You do not need to run this installer again for normal use. Re-run it only to repair/update the local helper or its tools."
