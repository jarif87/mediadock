$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$BuildPython = Join-Path $Root ".build-venv\Scripts\python.exe"
if (!(Test-Path $BuildPython)) {
  py -3 -m venv (Join-Path $Root ".build-venv")
  if ($LASTEXITCODE -ne 0) { throw "Could not create the MediaDock build environment." }
}
& $BuildPython -c "import sys; assert sys.version_info >= (3, 11), 'Python 3.11 or newer is required'"
if ($LASTEXITCODE -ne 0) { throw "Python 3.11 or newer is required to build MediaDock." }
& $BuildPython -m pip install --upgrade pip "yt-dlp[default]" pyinstaller
if ($LASTEXITCODE -ne 0) { throw "Could not install the MediaDock helper build dependencies." }
& $BuildPython -m PyInstaller --clean --noconfirm --onefile --name mediadock_host --collect-all yt_dlp --collect-all yt_dlp_ejs host.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller could not build the MediaDock helper." }
if (!(Test-Path "$Root\dist\mediadock_host.exe")) { throw "Native host executable was not created." }
Write-Host "Built the current yt-dlp and EJS helper."
