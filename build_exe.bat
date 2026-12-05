@echo off
rem Builds "dist\HPH SMP Head Tool.exe" and the mod-manager zip next to it.
rem Needs: pip install -r requirements.txt pyinstaller
rem PyNifly (third_party\pynifly, GPLv3) is bundled as data and imported from the unpack folder at run time.
cd /d "%~dp0"
python -m PyInstaller --noconfirm --onefile --windowed --name "HPH SMP Head Tool" ^
  --workpath build --distpath dist --specpath build ^
  --add-data "%~dp0third_party\pynifly;third_party\pynifly" ^
  --collect-submodules hph_male_plus --collect-submodules ui ^
  --hidden-import detect ^
  --hidden-import ctypes --hidden-import dataclasses --hidden-import enum --hidden-import typing ^
  --hidden-import json --hidden-import logging --hidden-import xml.etree.ElementTree --hidden-import hashlib ^
  --hidden-import struct --hidden-import math --hidden-import lz4.frame --hidden-import copy ^
  --hidden-import shutil --hidden-import subprocess --hidden-import tempfile ^
  --exclude-module matplotlib --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module tkinter ^
  --exclude-module IPython ^
  gui.py
if errorlevel 1 exit /b 1
python package.py
