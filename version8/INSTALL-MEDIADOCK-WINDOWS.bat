@echo off
setlocal
title MediaDock Windows Setup
pushd "%~dp0"
where powershell.exe >nul 2>nul
if errorlevel 1 (
  echo Windows PowerShell was not found. This installer requires Windows PowerShell.
  pause
  popd
  exit /b 1
)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0native-host\install-windows.ps1"
set "INSTALL_EXIT=%ERRORLEVEL%"
if not "%INSTALL_EXIT%"=="0" (
  echo.
  echo MediaDock setup did not finish. Read the error above and try again.
  pause
  popd
  exit /b %INSTALL_EXIT%
)
echo.
echo MediaDock helper setup completed.
echo Restart your browser before using MediaDock.
pause
popd
exit /b 0
