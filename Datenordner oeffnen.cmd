@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3.13 scripts\einrichten.py --ordner
if errorlevel 1 pause
