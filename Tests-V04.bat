@echo off
cd /d "%~dp0"
echo Tests automatiques V0.4 - sans lunettes
py -m unittest -v tests.test_quaternion_tracking tests.test_gyro_calibration tests.test_isolated_ipc tests.test_imu_poll_once tests.test_gravity_correction tests.test_stabilizer tests.test_panel_layout tests.test_workspace_layout tests.test_level_recenter tests.test_display_config
pause
