@echo off
REM Windows with Docker Desktop: build the image once, then run. Results land in .\results
cd /d "%~dp0"
docker build -t pqchain-bench .
if errorlevel 1 exit /b 1
docker run --rm -v "%cd%\results:/kit/results" pqchain-bench %*
