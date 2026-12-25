@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PROJECT=%~dp0"
set "PYTHONHOME="
set "PYTHONPATH="
set "VIRTUAL_ENV="
set "ENV_DIR=%LOCALAPPDATA%\Reelarium\venv"
set "REQ=%PROJECT%requirements.txt"
if not exist "%PROJECT%main.py" goto unavailable
if not exist "%REQ%" goto unavailable

rem Only reuse a development venv at its original location with a local base Python.
if not defined REELARIUM_PYTHON if exist "%PROJECT%.venv312\pyvenv.cfg" (
    findstr /i /l /c:"%PROJECT%.venv312" "%PROJECT%.venv312\pyvenv.cfg" >nul && (
        for /f "tokens=1,2,*" %%A in ('findstr /b /c:"executable = " "%PROJECT%.venv312\pyvenv.cfg"') do (
            if exist "%%C" if exist "%PROJECT%.venv312\Scripts\pythonw.exe" (
                set "ENV_DIR=%PROJECT%.venv312"
                goto launch
            )
        )
    )
)

if not exist "%ENV_DIR%\Scripts\python.exe" goto setup
"%ENV_DIR%\Scripts\python.exe" -I -c "import sys; sys.exit(sys.version_info[:2] not in [(3,12),(3,13)])" >nul 2>&1 || goto setup
if exist "%ENV_DIR%\installed.txt" (
    fc /b "%REQ%" "%ENV_DIR%\installed.txt" >nul && goto launch
)
goto install

:setup
echo Setting up Reelarium on this PC...
if defined REELARIUM_PYTHON (
    "%REELARIUM_PYTHON%" -I -c "import sys; sys.exit(sys.version_info[:2] not in [(3,12),(3,13)])" || goto missing
    "%REELARIUM_PYTHON%" -m venv "%ENV_DIR%" || goto failed
    goto install
)
for %%V in (3.13 3.12) do (
    py -%%V -V >nul 2>&1 && (
        py -%%V -m venv "%ENV_DIR%" || goto failed
        goto install
    )
)
python -I -c "import sys; sys.exit(sys.version_info[:2] not in [(3,12),(3,13)])" >nul 2>&1 && (
    python -m venv "%ENV_DIR%" || goto failed
    goto install
)
where uv >nul 2>&1 || goto missing
uv venv --python 3.12 --seed "%ENV_DIR%" || goto failed

:install
echo Installing Reelarium dependencies on this PC...
"%ENV_DIR%\Scripts\python.exe" -m pip install --disable-pip-version-check -r "%REQ%" || goto failed
"%ENV_DIR%\Scripts\python.exe" -c "import av, PIL, PySide6.QtWidgets" || goto failed
copy /y "%REQ%" "%ENV_DIR%\installed.txt" >nul || goto failed

:launch
rem Keep the script path absolute. A temporary pushd drive would disappear on popd.
start "" /d "%LOCALAPPDATA%" "%ENV_DIR%\Scripts\pythonw.exe" -B "%PROJECT%main.py" || goto failed
exit /b 0

:missing
echo Install 64-bit Python 3.13 or 3.12, or uv on this PC.
echo You can also set REELARIUM_PYTHON to the full path to python.exe.
goto failed
:unavailable
echo Cannot access main.py or requirements.txt. Check the shared drive.
:failed
echo Reelarium could not start. See the error above.
pause
exit /b 1
