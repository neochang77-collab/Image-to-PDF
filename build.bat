@echo off
REM One-click build. Requires Python 3.10+ from python.org (tick "Add to PATH").
python -m venv venv || goto :err
call venv\Scripts\activate
pip install -r requirements.txt || goto :err
REM --onedir (NOT --onefile): onefile unpacks to temp on every launch = the slow-start problem.
pyinstaller --noconfirm --clean --onedir --windowed --icon app.ico --name ImageToPDF ^
  --exclude-module tkinter --exclude-module numpy --exclude-module PySide6.QtNetwork ^
  --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtSvg ^
  --exclude-module PySide6.QtOpenGL --exclude-module PySide6.QtPdf app.py || goto :err
echo.
echo DONE:  dist\ImageToPDF\ImageToPDF.exe
pause & exit /b
:err
echo BUILD FAILED & pause
