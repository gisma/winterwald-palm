@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%~1"=="" (
  echo Ziehe die heruntergeladene ecowitt_datenhub-WHL-Datei auf diese CMD-Datei.
  echo Anleitung: Kursseite Daten - Messdaten aus dem Hub.
  pause
  exit /b 2
)
py -3 -m pip install --user --no-deps "%~1"
pause
