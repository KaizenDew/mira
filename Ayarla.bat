@echo off
rem Mira - kolay kurulum sihirbazi: yapay zeka anahtari, ses, Google, Spotify, telefon, yedek, acilis.
rem Her adim Enter ile atlanabilir. Tek adim icin: Ayarla.bat --adim yapay-zeka
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Once Kur.bat ile kurulumu yap.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m mira.kurulum %*
pause
