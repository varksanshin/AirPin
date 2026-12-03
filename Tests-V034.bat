@echo off
cd /d "%~dp0"
echo Tests automatiques V0.3.4 (rotations, calibration, pipe IMU) - sans lunettes
py -m unittest -v tests.test_quaternion_tracking tests.test_gyro_calibration tests.test_isolated_ipc tests.test_imu_poll_once
pause
