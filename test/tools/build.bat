@echo off
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul 2>&1
if errorlevel 1 exit /b %errorlevel%
cd /d "%~dp0..\.."
if errorlevel 1 exit /b %errorlevel%
msbuild hoi4mcpagent.sln /p:Configuration=Release /p:Platform=x64 /v:minimal /nologo
set "BUILD_EXIT=%errorlevel%"
echo MSBUILD_EXIT=%BUILD_EXIT%
exit /b %BUILD_EXIT%
