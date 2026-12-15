@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

:: ============================================================================
::  Cerra.AI Board - Instalador Hibrido (GitHub Publico + Internet + Pendrive)
::  Configure abaixo a URL do seu repositorio publico no GitHub antes de usar.
:: ============================================================================
set "GITHUB_REPO=renato0503/cerra-ai-board"
set "GITHUB_BRANCH=main"
set "INSTALL_DIR=%LOCALAPPDATA%\CerraAIBoard"
set "SCRIPT_DIR=%~dp0"

echo ============================================================
echo   Cerra.AI Board - Instalador 1-Clique (Open-Core)
echo ============================================================
echo.

:: 1. Verificar / Instalar Python 3.12
set "PY_CMD="
py -3.12 --version >nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=py -3.12"
) else (
    python --version 2>nul | findstr /C:"3.12." >nul
    if !errorlevel!==0 set "PY_CMD=python"
)

if not defined PY_CMD (
    echo [1/6] Python 3.12 nao encontrado. Tentando instalar via winget...
    winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
    if !errorlevel! NEQ 0 (
        echo [ERRO] Instale o Python 3.12 ^(64-bit^) em https://www.python.org/downloads/
        echo        marque "Add python.exe to PATH" e rode este instalador novamente.
        pause
        exit /b 1
    )
    set "PY_CMD=py -3.12"
) else (
    echo [1/6] Python 3.12 detectado ^(%PY_CMD%^).
)

:: 2. Verificar / Instalar Ollama
where ollama >nul 2>&1
if %errorlevel% NEQ 0 (
    if not exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
        echo [2/6] Ollama nao encontrado. Tentando instalar via winget...
        winget install --id Ollama.Ollama -e --source winget --accept-package-agreements --accept-source-agreements
        if !errorlevel! NEQ 0 (
            echo [AVISO] Nao foi possivel instalar o Ollama automaticamente.
            echo         Baixe em https://ollama.com/download e instale depois.
        )
    ) else (
        echo [2/6] Ollama detectado.
    )
) else (
    echo [2/6] Ollama detectado.
)

:: 3. Baixar codigo mais recente do GitHub publico (ou usar copia local se existir CerraBoard\)
echo [3/6] Obtendo Cerra.AI Board...
if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"

if exist "%SCRIPT_DIR%CerraBoard\desktop_app.py" (
    echo       Usando copia local do pendrive...
    robocopy "%SCRIPT_DIR%CerraBoard" "%INSTALL_DIR%" /E /NFL /NDL /NJH /NJS /NC /NS >nul
) else (
    echo       Baixando versao mais recente de github.com/%GITHUB_REPO%...
    set "ZIP_TMP=%TEMP%\cerra_board_main.zip"
    set "EXT_TMP=%TEMP%\cerra_board_extract"
    if exist "!EXT_TMP!" rmdir /s /q "!EXT_TMP!"
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
      "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; " ^
      "Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/%GITHUB_REPO%/archive/refs/heads/%GITHUB_BRANCH%.zip' -OutFile '!ZIP_TMP!'; " ^
      "Expand-Archive -Path '!ZIP_TMP!' -DestinationPath '!EXT_TMP!' -Force"
    if !errorlevel! NEQ 0 (
        echo [ERRO] Falha ao baixar de github.com/%GITHUB_REPO%.
        echo        Confira se o repositorio publico ja foi publicado e se ha internet.
        pause
        exit /b 1
    )
    for /d %%D in ("!EXT_TMP!\*") do (
        robocopy "%%D" "%INSTALL_DIR%" /E /NFL /NDL /NJH /NJS /NC /NS >nul
    )
    del /q "!ZIP_TMP!" 2>nul
    rmdir /s /q "!EXT_TMP!" 2>nul
)

:: 4. Aplicar pacote privado do pendrive (marca, templates, personas) se presente
if exist "%SCRIPT_DIR%pacote-jiani-privado\tema.json" (
    echo       Aplicando identidade visual privada do pendrive...
    copy /y "%SCRIPT_DIR%pacote-jiani-privado\tema.json" "%INSTALL_DIR%\templates\tema\tema.json" >nul
)
if exist "%SCRIPT_DIR%pacote-jiani-privado\personas\library.json" (
    echo       Aplicando biblioteca de personas privada do pendrive...
    if not exist "%USERPROFILE%\.cerra_board\personas" mkdir "%USERPROFILE%\.cerra_board\personas"
    copy /y "%SCRIPT_DIR%pacote-jiani-privado\personas\library.json" "%USERPROFILE%\.cerra_board\personas\library.json" >nul
)

:: 5. Criar .venv e instalar dependencias (offline se houver wheels\, senao via internet)
echo [4/6] Preparando ambiente virtual e instalando dependencias...
if not exist "%INSTALL_DIR%\.venv\Scripts\python.exe" (
    %PY_CMD% -m venv "%INSTALL_DIR%\.venv"
)
if exist "%SCRIPT_DIR%wheels\*.whl" (
    "%INSTALL_DIR%\.venv\Scripts\python.exe" -m pip install --no-index --find-links="%SCRIPT_DIR%wheels" -r "%INSTALL_DIR%\requirements.txt" --quiet
) else (
    "%INSTALL_DIR%\.venv\Scripts\python.exe" -m pip install -r "%INSTALL_DIR%\requirements.txt" --quiet
)
if %errorlevel% NEQ 0 (
    echo [ERRO] Falha ao instalar dependencias Python.
    pause
    exit /b 1
)

:: 6. Criar atalhos e baixar modelos locais recomendados no Ollama
echo [5/6] Criando atalhos na Area de Trabalho e Menu Iniciar...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; " ^
  "$desktop = [Environment]::GetFolderPath('Desktop'); " ^
  "$startMenu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Cerra.AI Board.lnk'; " ^
  "foreach ($lnkPath in @((Join-Path $desktop 'Cerra.AI Board.lnk'), $startMenu)) { " ^
  "  $sc = $ws.CreateShortcut($lnkPath); " ^
  "  $sc.TargetPath = '%INSTALL_DIR%\.venv\Scripts\pythonw.exe'; " ^
  "  $sc.Arguments = 'desktop_app.py'; " ^
  "  $sc.WorkingDirectory = '%INSTALL_DIR%'; " ^
  "  $sc.IconLocation = '%INSTALL_DIR%\assets\cerra_board.ico'; " ^
  "  $sc.Description = 'Cerra.AI Board - IA Local para Conselhos'; " ^
  "  $sc.Save(); " ^
  "}"

echo [6/6] Verificando modelos locais no Ollama...
set "OLLAMA_EXE=ollama"
where ollama >nul 2>&1
if %errorlevel% NEQ 0 (
    if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
)
echo.
set /p PULL_MODELS="Deseja baixar agora os modelos recomendados (qwen3:8b + nomic-embed-text)? [S/N]: "
if /I "%PULL_MODELS%"=="S" (
    "%OLLAMA_EXE%" pull qwen3:8b
    "%OLLAMA_EXE%" pull nomic-embed-text
)

echo.
echo ============================================================
echo   Cerra.AI Board instalado com sucesso!
echo   Abra pelo icone "Cerra.AI Board" na Area de Trabalho.
echo ============================================================
echo.
pause
