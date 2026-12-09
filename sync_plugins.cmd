@echo off
setlocal

if not "%~2"=="" (
    echo Usage: %~nx0 [GEX-profile-folder]
    exit /b 2
)
set "GEX_PLUGIN_PROFILE=%USERPROFILE%\Joystick Gremlin Ex"
if not "%~1"=="" set "GEX_PLUGIN_PROFILE=%~f1"
set "GEX_PLUGIN_DESTINATION=%GEX_PLUGIN_PROFILE%\plugins"

call :sync "%~dp0plugins"
if errorlevel 1 exit /b %errorlevel%

if not exist "%~dp0local_plugins\." goto :complete
call :sync "%~dp0local_plugins"
if errorlevel 1 exit /b %errorlevel%

:complete

echo Synced available plugins to "%GEX_PLUGIN_DESTINATION%"
exit /b 0

:sync
if not exist "%~1\." (
    echo Plugin source not found: "%~1"
    exit /b 1
)
rem Preserve each plugin's subfolder so scripts and sibling files stay together.
robocopy "%~1" "%GEX_PLUGIN_DESTINATION%" /E /XJ /R:1 /W:1 /NP /NFL /NDL /NJH /NJS /XD __pycache__ .git /XF *.pyc *.pyo
if errorlevel 8 exit /b %errorlevel%
exit /b 0
