@echo off
cd /d "%~dp0"
title RayNeo Spatial V0.3.4
echo RayNeo Spatial V0.3.4
echo  1. Win+P : choisir Etendre.
echo  2. Posez les lunettes IMMOBILES sur une table (ne pas les porter).
echo  3. Apres la calibration (barre verte sur les lunettes), mettez-les puis Ctrl+Alt+R.
echo  Quitter : Ctrl+Alt+Q ou Echap. Logs : dossier logs\
echo.
py spatial_v034.py %*
echo.
echo Code de sortie : %ERRORLEVEL%   (logs dans le dossier logs\)
pause
