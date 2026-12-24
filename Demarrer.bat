@echo off
title RC Motion 3 - manette virtuelle
cd /d "%~dp0"
python rc_motion_gamepad.py %*
pause
