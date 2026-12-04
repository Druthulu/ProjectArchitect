@echo off
rem install.cmd -- Windows bootstrap: find (or install) a Python 3.12+
rem interpreter, then hand off every argument to pa_install.py --root (3.36: it clones
rem PA3's source and installs only a signed release).  No other logic lives here; see pa_install.py --help.
rem
rem   install.cmd [--dry-run] [--yes] [--config-dir DIR] [--source URL] ...
setlocal
goto :main

:find_interpreter
for %%C in ("py -3" "python" "python3") do (
    if not defined PY (
        %%~C -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>nul
        if not errorlevel 1 set "PY=%%~C"
    )
)
goto :eof

:parse_config_dir
set "CONFIG_DIR="
set "SOURCE="
set "SKIP_NEXT="
:parse_loop
if "%~1"=="" goto :parse_done
if defined SKIP_NEXT (
    set "SKIP_NEXT="
    shift
    goto :parse_loop
)
if "%~1"=="--config-dir" (
    set "CONFIG_DIR=%~2"
    set "SKIP_NEXT=1"
    shift
    shift
    goto :parse_loop
)
if "%~1"=="--source" (
    set "SOURCE=%~2"
    set "SKIP_NEXT=1"
    shift
    shift
    goto :parse_loop
)
shift
goto :parse_loop
:parse_done
if not defined CONFIG_DIR (
    if defined CLAUDE_CONFIG_DIR (
        set "CONFIG_DIR=%CLAUDE_CONFIG_DIR%"
    ) else (
        set "CONFIG_DIR=%USERPROFILE%\.claude"
    )
)
goto :eof

:main
rem 3.11 T6: a double-click runs this file as `cmd /c "<path>\install.cmd"`; the installer then keeps
rem the window open at the end, unless a shell shares the console (a PowerShell or bash run also uses cmd /c)
echo %cmdcmdline% | find /i "%~nx0" >nul 2>nul && set "PA3_DOUBLECLICK=1"
echo.
echo   Project Architect 3.0 -- installing for this machine.
echo   This sets PA3 up once for your Claude config; your repositories are not touched yet.
echo.
set "PY="
call :find_interpreter

if not defined PY (
    echo No Python 3.12+ interpreter found on PATH; installing via winget...
    winget install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements
    call :find_interpreter
)

if not defined PY (
    echo Could not find or install a Python 3.12+ interpreter.
    if defined PA3_DOUBLECLICK pause
    exit /b 1
)

echo Using interpreter: %PY%

call :parse_config_dir %*

rem Without git: the installer beside this script, with no clone
where git >nul 2>nul
if errorlevel 1 (
    echo git not found on PATH; running the local installer without a clone.
    %PY% "%~dp0pa_install.py" --root --no-clone %*
    exit /b %ERRORLEVEL%
)

rem 3.36: this script's own installer (the one just downloaded) clones PA3's source, or puts a clone's
rem origin back and fetches it, checks the newest release's signature and installs exactly that release;
rem nothing from the clone runs first
%PY% "%~dp0pa_install.py" --root %*
exit /b %ERRORLEVEL%
