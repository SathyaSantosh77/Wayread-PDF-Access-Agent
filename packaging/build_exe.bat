@echo off
rem Builds dist\PDFAccess\PDFAccess.exe. Run this from the project folder, with .venv active:
rem     packaging\build_exe.bat
rem It must be run on Windows: PyInstaller makes a program for the system it runs on.
setlocal
pip install --upgrade pyinstaller wxPython ocrmypdf
pip install -e .
pyinstaller --noconfirm --clean --windowed --name PDFAccess ^
  --paths src ^
  --collect-all opendataloader_pdf ^
  --collect-all langdetect ^
  --collect-all langgraph ^
  --collect-all langchain_core ^
  --collect-all pikepdf ^
  --collect-all pdfplumber ^
  --collect-all pdfminer ^
  --collect-all wx ^
  --collect-all ocrmypdf ^
  --collect-data rfc3987_syntax ^
  --hidden-import wx.html2 ^
  --add-data "src\pdfaccess\assets;pdfaccess\assets" ^
  --add-data "src\pdfaccess\fonts;pdfaccess\fonts" ^
  --icon src\pdfaccess\assets\icon.ico ^
  --hidden-import pdfaccess.cli ^
  packaging\gui_entry.py
if errorlevel 1 (
  echo The build failed. Read the last lines above.
  exit /b 1
)
rem Licence texts go next to the program: ours, and those of every part it ships with.
copy /y LICENSE dist\PDFAccess\LICENSE.txt >nul
copy /y packaging\THIRD-PARTY-NOTICES.txt dist\PDFAccess\ >nul
xcopy /e /i /y /q packaging\licenses dist\PDFAccess\licenses >nul
echo.
echo Done. Run dist\PDFAccess\PDFAccess.exe . Share the whole dist\PDFAccess folder, zipped.
