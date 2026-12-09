@echo off
echo Starting GremlinEx release upload...
call "%~dp0deploy.bat" --push-only
exit /b %errorlevel%
