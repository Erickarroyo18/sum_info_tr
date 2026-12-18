@echo off
setlocal EnableExtensions DisableDelayedExpansion

title Prospect Cleaner - Version 2.0

rem No depender del directorio desde el que se invoque el BAT.
set "RESULT=1"
set "PAUSE_ON_EXIT=0"
set "SETUP_ONLY=0"
set "POLICY_FLAG="
set "MODE_FLAG="
set "DECISIONS="
set "BASE_PYTHON="
set "VENV_PYTHON=.venv\Scripts\python.exe"

rem Aislamiento del entorno Python de este proyecto.
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"

pushd "%~dp0" || exit /b 1

rem =====================================================
rem 1. Seleccionar modo de ejecucion
rem =====================================================

if "%~1"=="" goto :default_campaign
if /I "%~1"=="--setup-only" goto :setup_mode

rem Una campana explicita es conservadora por defecto.
set "CAMPAIGN=%~1"

:next_option
shift
if "%~1"=="" goto :check_structure
if /I "%~1"=="--allow-unmatched-outside-campaign" goto :enable_policy
if /I "%~1"=="--offline" goto :offline
if /I "%~1"=="--online" goto :online
if /I "%~1"=="--decisions" goto :decisions
goto :usage_error

:enable_policy
set "POLICY_FLAG=--allow-unmatched-outside-campaign"
goto :next_option

:offline
if defined MODE_FLAG goto :usage_error
set "MODE_FLAG=--offline"
goto :next_option

:online
if defined MODE_FLAG goto :usage_error
if defined DECISIONS goto :usage_error
set "MODE_FLAG=--online"
goto :next_option

:decisions
if "%MODE_FLAG%"=="--online" goto :usage_error
if defined DECISIONS goto :usage_error
if "%~2"=="" goto :usage_error
set "DECISIONS=%~f2"
shift
goto :next_option

:default_campaign
rem Doble clic: campana validada en esta version.
set "CAMPAIGN=%CD%\campaigns\campana_a.json"
set "POLICY_FLAG=--allow-unmatched-outside-campaign"
set "PAUSE_ON_EXIT=1"
goto :check_structure

:setup_mode
if not "%~2"=="" goto :usage_error
set "SETUP_ONLY=1"
goto :check_structure

:usage_error
echo ERROR: Argumentos no reconocidos.
echo Uso:
echo   intro.bat
echo   intro.bat --setup-only
echo   intro.bat "campaigns\campana_a.json" --offline
echo   intro.bat "campaigns\campana_a.json" --online
echo   intro.bat "campaigns\campana_a.json" --decisions "revision.json"
echo   intro.bat "campaigns\campana_a.json" --allow-unmatched-outside-campaign
set "RESULT=2"
goto :finish

rem =====================================================
rem 2. Validar estructura del proyecto
rem =====================================================

:check_structure

echo =====================================================
echo            PROSPECT CLEANER - VERSION 2.0
echo =====================================================
echo Proyecto: "%CD%"
echo.

echo [1/6] Verificando estructura...

if not exist "requirements.txt" (
    echo ERROR: No existe requirements.txt.
    goto :finish
)

if not exist "prospect_cleaner\cli.py" (
    echo ERROR: No se encontro el codigo fuente.
    goto :finish
)

if "%SETUP_ONLY%"=="1" goto :check_venv

for %%I in ("%CAMPAIGN%") do set "CAMPAIGN=%%~fI"

echo Campana: "%CAMPAIGN%"

if not exist "%CAMPAIGN%" (
    echo ERROR: No se encontro el archivo de configuracion.
    goto :finish
)

for %%I in ("%CAMPAIGN%") do set "SETTINGS=%%~dpnI.settings.json"

if not exist "%SETTINGS%" (
    echo ERROR: No se encontro la configuracion comercial.
    echo Archivo esperado: "%SETTINGS%"
    goto :finish
)

if defined POLICY_FLAG (
    echo Politica: permitir oportunidades sin coincidencia externa.
) else (
    echo Politica: comparacion conservadora.
)

rem =====================================================
rem 3. Detectar o instalar Python y preparar .venv
rem =====================================================

:check_venv

echo.
echo [2/6] Verificando entorno virtual...

if not exist "%VENV_PYTHON%" goto :setup_python

call :validate_venv
if not errorlevel 1 goto :dependencies

echo El entorno virtual existente no es compatible.

:setup_python

echo Buscando Python 3.12...

call :find_python
if not errorlevel 1 goto :create_venv

echo Python 3.12 no encontrado.
echo Iniciando instalacion para el usuario actual...

where.exe winget.exe >nul 2>&1
if errorlevel 1 goto :local_installer

winget install ^
    --id Python.Python.3.12 ^
    --exact ^
    --source winget ^
    --scope user ^
    --silent ^
    --accept-package-agreements ^
    --accept-source-agreements ^
    --disable-interactivity

if errorlevel 1 (
    echo AVISO: WinGet no pudo instalar Python.
    goto :local_installer
)

rem No depender de los cambios de PATH de la sesion actual.
call :find_python
if not errorlevel 1 goto :create_venv

echo ERROR: Python instalado pero no localizado.
echo Cierra la terminal y vuelve a ejecutar intro.bat.
goto :finish

:local_installer

rem Alternativa opcional: instalador oficial proporcionado por TI.
set "INSTALLER=installers\python-3.12.exe"

if not exist "%INSTALLER%" (
    echo ERROR: No esta disponible la instalacion de Python 3.12.
    echo Solicita a TI el instalador oficial o habilitar WinGet.
    goto :finish
)

echo Verificando la firma del instalador local...

powershell.exe -NoProfile -NonInteractive -Command "$s = Get-AuthenticodeSignature -LiteralPath 'installers\python-3.12.exe'; if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Python Software Foundation') { exit 1 }"

if errorlevel 1 (
    echo ERROR: El instalador no tiene una firma valida.
    goto :finish
)

echo Instalando Python desde el archivo local...

start "" /wait "%INSTALLER%" ^
    /quiet ^
    InstallAllUsers=0 ^
    Include_pip=1 ^
    Include_launcher=0 ^
    Include_test=0 ^
    PrependPath=0 ^
    AssociateFiles=0 ^
    Shortcuts=0 ^
    TargetDir="%LOCALAPPDATA%\Programs\Python\Python312"

if errorlevel 1 (
    echo ERROR: Fallo la instalacion local.
    goto :finish
)

call :find_python
if errorlevel 1 (
    echo ERROR: No se pudo localizar Python 3.12.
    goto :finish
)

:create_venv

echo Python localizado: "%BASE_PYTHON%"

if not exist ".venv" goto :build_venv

rem No eliminar entornos ya existentes.
set "BACKUP=.venv.backup-%RANDOM%-%RANDOM%"

echo Respaldando entorno virtual anterior en "%BACKUP%"...
ren ".venv" "%BACKUP%"

if errorlevel 1 (
    echo ERROR: No se pudo respaldar el entorno anterior.
    goto :finish
)

:build_venv

echo Creando entorno virtual...

"%BASE_PYTHON%" -m venv .venv

if errorlevel 1 (
    echo ERROR: No fue posible crear el entorno virtual.
    goto :finish
)

call :validate_venv

if errorlevel 1 (
    echo ERROR: El entorno virtual creado no es valido.
    goto :finish
)

rem =====================================================
rem 4. Instalar o verificar las dependencias
rem =====================================================

:dependencies

"%VENV_PYTHON%" --version

echo.
echo [3/6] Verificando dependencias...

"%VENV_PYTHON%" -m pip --version >nul 2>&1
if not errorlevel 1 goto :install_dependencies

echo Preparando pip...

"%VENV_PYTHON%" -m ensurepip --upgrade

if errorlevel 1 (
    echo ERROR: No se pudo preparar pip.
    goto :finish
)

:install_dependencies

"%VENV_PYTHON%" -m pip install ^
    --require-virtualenv ^
    --disable-pip-version-check ^
    --no-input ^
    -r requirements.txt

if errorlevel 1 (
    echo ERROR: No se pudieron instalar las dependencias.
    echo Comprueba la conexion o las politicas del equipo.
    goto :finish
)

"%VENV_PYTHON%" -m pip check

if errorlevel 1 (
    echo ERROR: Existen dependencias incompatibles.
    goto :finish
)

rem =====================================================
rem 5. Comprobar el sistema
rem =====================================================

echo.
echo [4/6] Verificando modulos de Prospect Cleaner...

"%VENV_PYTHON%" -c "import pandas; import openpyxl; import prospect_cleaner.cli"

if errorlevel 1 (
    echo ERROR: No se pudo importar Prospect Cleaner.
    goto :finish
)

echo Entorno base configurado correctamente.
echo El modulo opcional de Gemini requiere instalacion separada autorizada por TI.
echo La CLI solicita confirmacion antes de cualquier consulta.

if "%SETUP_ONLY%"=="1" goto :run_tests

rem =====================================================
rem 6. Procesar la campana
rem =====================================================

echo.
echo [5/6] Procesando campana...
echo Recomendacion: cierra LEADS.xlsx si esta abierto.
echo.

if defined DECISIONS goto :apply_decisions
"%VENV_PYTHON%" -m prospect_cleaner.cli --campaign "%CAMPAIGN%" %POLICY_FLAG% %MODE_FLAG%
set "RESULT=%ERRORLEVEL%"
goto :cli_result

:apply_decisions
"%VENV_PYTHON%" -m prospect_cleaner.cli --campaign "%CAMPAIGN%" %POLICY_FLAG% --offline --decisions "%DECISIONS%"
set "RESULT=%ERRORLEVEL%"

:cli_result

if not "%RESULT%"=="0" (
    echo.
    echo ERROR: La campana no pudo finalizar.
    echo Si Excel mantiene abierto el archivo de salida, cierralo.
    goto :finish
)

rem Verificar que existen el Excel y el reporte.
echo.
echo [6/6] Verificando archivos de salida...

"%VENV_PYTHON%" -c "import sys; from prospect_cleaner.config import load_campaign_config; p=load_campaign_config(sys.argv[1]).output_path; sys.exit(0 if p.is_file() and p.with_suffix('.report.json').is_file() else 1)" "%CAMPAIGN%"

if errorlevel 1 (
    set "RESULT=1"
    echo ERROR: No se pudieron verificar los archivos de salida.
    goto :finish
)

rem Abrir la carpeta real configurada, sin abrir ni bloquear el Excel.
"%VENV_PYTHON%" -c "import os,sys; from prospect_cleaner.config import load_campaign_config; os.startfile(str(load_campaign_config(sys.argv[1]).output_path.parent))" "%CAMPAIGN%"

if errorlevel 1 echo AVISO: Abre manualmente la carpeta de resultados.

echo Consulta LEADS_READY y las hojas de auditoria.
goto :finish

rem =====================================================
rem Modo de preparacion y pruebas, sin archivos comerciales
rem =====================================================

:run_tests

echo.
echo [5/6] Ejecutando pruebas sin consultas externas de enriquecimiento...
"%VENV_PYTHON%" -m pytest -q
set "RESULT=%ERRORLEVEL%"
echo [6/6] Pruebas finalizadas.
goto :finish

rem =====================================================
rem Subrutinas de deteccion de Python
rem =====================================================

:validate_venv

"%VENV_PYTHON%" -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) and sys.prefix != sys.base_prefix else 1)"
exit /b %ERRORLEVEL%

:find_python

set "BASE_PYTHON="

call :try_python "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
call :try_python "%LOCALAPPDATA%\Programs\Python\Python312-64\python.exe"
call :try_python "%ProgramFiles%\Python312\python.exe"
call :try_python "%ProgramFiles%\Python 3.12\python.exe"

if defined BASE_PYTHON exit /b 0

for %%K in (
    "HKCU\Software\Python\PythonCore\3.12\InstallPath"
    "HKLM\Software\Python\PythonCore\3.12\InstallPath"
    "HKLM\Software\WOW6432Node\Python\PythonCore\3.12\InstallPath"
) do (
    for /f "tokens=2,*" %%A in ('reg query "%%~K" /v ExecutablePath 2^>nul') do (
        if /I "%%A"=="REG_SZ" call :try_python "%%B"
    )
)

if defined BASE_PYTHON exit /b 0

where.exe py.exe >nul 2>&1

if not errorlevel 1 (
    for /f "delims=" %%P in ('py -3.12 -c "import sys; print(sys.executable)" 2^>nul') do (
        call :try_python "%%P"
    )
)

if defined BASE_PYTHON exit /b 0

for /f "delims=" %%P in ('where.exe python.exe 2^>nul') do (
    call :try_python "%%P"
)

if defined BASE_PYTHON exit /b 0

exit /b 1

:try_python

if defined BASE_PYTHON exit /b 0
if not exist "%~1" exit /b 1

rem No intentar abrir los alias de Microsoft Store.
if /I "%~dp1"=="%LOCALAPPDATA%\Microsoft\WindowsApps\" exit /b 1

"%~1" -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) and sys.prefix == sys.base_prefix else 1)" >nul 2>&1

if errorlevel 1 exit /b 1

set "BASE_PYTHON=%~1"
exit /b 0

rem =====================================================
rem Resultado final
rem =====================================================

:finish

echo.
echo =====================================================

if "%RESULT%"=="0" (
    echo PROCESO FINALIZADO CORRECTAMENTE.
) else (
    echo PROCESO INTERRUMPIDO POR UN ERROR.
    echo Codigo de salida: %RESULT%
)

echo =====================================================

popd

if "%PAUSE_ON_EXIT%"=="1" pause

exit /b %RESULT%