@echo off
REM Convenience wrapper for 32-bit SHG EXE build.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_exe_32bit.ps1" %*
exit /b %ERRORLEVEL%
