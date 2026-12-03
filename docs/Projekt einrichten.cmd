@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Winterwald: Datenordner einrichten
py -3.13 --version >nul 2>&1
if errorlevel 1 (
  echo Python 3.13 fehlt. Bitte zuerst die Anleitung Projekt einrichten, Schritt 4 ausfuehren.
  pause
  exit /b 1
)
py -3.13 scripts\einrichten.py
pause
