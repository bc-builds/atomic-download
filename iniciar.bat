@echo off
rem Windows: doble clic. Para usarla desde el movil: iniciar.bat --wifi
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || python -m venv .venv
echo Comprobando actualizaciones...
.venv\Scripts\python -m pip install -q --disable-pip-version-check -U -r requirements.txt
.venv\Scripts\python app.py %*
pause
