@echo off
cd /d "%~dp0"
echo Supprime les ecrans virtuels crees par RayNeo Spatial et restaure la disposition.
py display_worker.py --restore
pause
