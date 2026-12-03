@echo off
cd /d "%~dp0"
title RayNeo Spatial V0.4 - 3 ecrans
echo RayNeo Spatial V0.4 : 3 ecrans (gauche virtuel / PC / droite virtuel)
echo  1. Mettez les lunettes puis Win+P : Etendre (PAS Dupliquer).
echo  2. Posez les lunettes IMMOBILES pour la calibration (barre verte).
echo  3. Remettez-les, regardez l ecran central, Ctrl+Alt+R.
echo  Glissez vos fenetres Windows a gauche / a droite comme sur de vrais ecrans.
echo  Ctrl+Alt+S stabilisation, Ctrl+Alt+= / - zoom, Ctrl+Alt+Q quitter.
echo.
py spatial_v04.py %*
echo.
echo Code de sortie : %ERRORLEVEL%   (logs dans le dossier logs\)
pause
