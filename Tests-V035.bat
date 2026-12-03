@echo off
cd /d "%~dp0"
echo Tests automatiques V0.3.5 - sans lunettes
py -m unittest -v tests.test_quaternion_tracking tests.test_gyro_calibration tests.test_isolated_ipc tests.test_imu_poll_once tests.test_gravity_correction tests.test_stabilizer
pause
