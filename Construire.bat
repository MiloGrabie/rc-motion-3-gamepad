@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller || exit /b 1
python -m PyInstaller --noconfirm --clean --onefile --windowed --name RC-Motion-3 --collect-all vgamepad --icon icone.ico --add-data "icone.ico;." --add-data "LICENCES-TIERS.txt;." ecran.py
