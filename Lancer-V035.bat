@echo off
cd /d "%~dp0"
title RayNeo Spatial V0.3.5
echo RayNeo Spatial V0.3.5  (correction de gravite + stabilisation)
echo  1. Win+P : choisir Etendre.
echo  2. Posez les lunettes IMMOBILES sur une table (ne pas les porter).
echo  3. Apres la barre verte, mettez-les puis Ctrl+Alt+R.
echo  Ctrl+Alt+S : stabilisation ON/OFF   Ctrl+Alt+Q ou Echap : quitter
echo.
py spatial_v035.py %*
echo.
echo Code de sortie : %ERRORLEVEL%   (logs dans le dossier logs\)
pause
