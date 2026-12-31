@echo off
rem Monitoring 3.0 beta : revenir a la 2.0 gardee sur ce PC (%LOCALAPPDATA%\Monitoring\anciennes).
rem Double-clic : la fenetre "Mise a jour de Monitoring" ferme Monitoring, range la 3.0 (gardee elle aussi),
rem reinstalle la 2.0 et la relance. Si aucune 2.0 n'est gardee, elle le dit et ne touche a rien.
rem MiseAJour.exe est copie hors du dossier de l'appli avant d'etre lance : ce dossier va etre deplace.
setlocal
set "MAJ=%LOCALAPPDATA%\Monitoring\maj"
if not exist "%MAJ%" mkdir "%MAJ%"
cd /d "%MAJ%"
set "EXE=%MAJ%\MiseAJour_retour.exe"
copy /y "%~dp0MiseAJour.exe" "%EXE%" >nul 2>&1
if errorlevel 1 (
  echo Copie de MiseAJour.exe impossible ^(absent a cote de ce fichier, ou deja ouvert^) : rien n'a ete change.
  pause
  exit /b 1
)
if not exist "%EXE%" (
  echo MiseAJour.exe introuvable a cote de ce fichier : rien n'a ete change.
  pause
  exit /b 1
)
start "" "%EXE%" --revenir 2
exit /b 0
