@echo off
cd /d "%~dp0"
title Test IMU V0.3.4 (sans OpenGL)
echo Test IMU seul, 20 secondes. Laissez les lunettes posees immobiles.
echo Attendu : rate ~497Hz, cal=100%% apres ~3 s, WORKER EXIT code=0.
echo.
py imu_worker.py --console --seconds 20
echo.
echo Code de sortie : %ERRORLEVEL%
pause
