@echo off
cd /d "%~dp0"
title RayNeo Spatial V0.4.3 - 3 ecrans
echo RayNeo Spatial V0.4.3 : 3 ecrans (gauche virtuel / PC / droite virtuel)
echo  Les lunettes peuvent etre en Dupliquer ou Etendre : tout est restaure a la fermeture.
echo  1. Posez les lunettes IMMOBILES pour la calibration (barre verte).
echo  2. Mettez-les, regardez l ecran central, Ctrl+Alt+R.
echo     Le recentrage est a niveau : les ecrans lateraux vous entourent.
echo  Glissez vos fenetres Windows a gauche / a droite comme sur de vrais ecrans.
echo  Ctrl+Alt+R recentrer, Ctrl+Alt+S stabilisation, Ctrl+Alt+= / - zoom, Ctrl+Alt+Q quitter.
echo.
py spatial_v04.py %*
echo.
echo Code de sortie : %ERRORLEVEL%   (logs dans le dossier logs\)
pause
