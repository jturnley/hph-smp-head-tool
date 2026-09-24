@echo off
rem Builds "dist\HPH SMP Head Tool.exe" and the mod-manager zip next to it.
rem Needs: pip install -r requirements.txt pyinstaller
cd /d "%~dp0"
python -m PyInstaller --noconfirm --onefile --windowed --name "HPH SMP Head Tool" ^
  --workpath build --distpath dist --specpath build ^
  --hidden-import ctypes --hidden-import dataclasses --hidden-import enum --hidden-import typing ^
  --hidden-import json --hidden-import logging --hidden-import xml.etree.ElementTree --hidden-import hashlib ^
  --hidden-import struct --hidden-import math --hidden-import lz4.frame ^
  --exclude-module matplotlib --exclude-module PyQt5 --exclude-module PySide6 --exclude-module IPython ^
  gui.py
if errorlevel 1 exit /b 1
python package.py
