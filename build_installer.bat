@echo off
REM Builds installer\ImageToPDF_Setup_<version>.exe  (needs Inno Setup 6: https://jrsoftware.org/isdl.php)
if not exist dist\ImageToPDF\ImageToPDF.exe ( echo Run build.bat first. & pause & exit /b 1 )
set "ISCC="
for %%P in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe") do if exist %%P set "ISCC=%%~P"
if not defined ISCC ( echo Inno Setup 6 not found - install it first. & pause & exit /b 1 )
"%ISCC%" installer.iss || ( echo INSTALLER BUILD FAILED & pause & exit /b 1 )
echo.
echo DONE:  installer\ImageToPDF_Setup_*.exe
pause
