@echo off
title RC Motion 3 - ecran de controle
cd /d "%~dp0"
python ecran.py %*
if errorlevel 1 pause
