@echo off
rem Mira - tek tikla kurulum. Cift tikla; gerekenleri (Python, Node.js) kurar, Mira'yi hazirlar ve baslatir.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0kur.ps1" %*
pause
