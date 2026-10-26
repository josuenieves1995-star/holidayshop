@echo off
cd /d "%~dp0"
echo Starting Trading AI Agents (PC mode)...
start "Main Stock Agent" cmd /k "python main.py"
timeout /t 3 /nobreak >nul
start "Penny Stock Agent" cmd /k "python -m penny.main"
echo Both agents are running in separate windows. Close them to stop.
pause
