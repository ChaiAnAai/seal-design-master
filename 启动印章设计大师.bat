@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"

set "PYW_CMD="
set "PY_CMD="

where pythonw >nul 2>&1 && set "PYW_CMD=pythonw"
where python >nul 2>&1 && set "PY_CMD=python"

if not defined PYW_CMD (
    where pyw >nul 2>&1 && (
        pyw -3 -c "import sys" >nul 2>&1
        if not errorlevel 1 (
            set "PYW_CMD=pyw -3"
        ) else (
            set "PYW_CMD=pyw"
        )
    )
)
if not defined PY_CMD (
    where py >nul 2>&1 && (
        py -3 -c "import sys" >nul 2>&1
        if not errorlevel 1 (
            set "PY_CMD=py -3"
        ) else (
            set "PY_CMD=py"
        )
    )
)

if not defined PY_CMD if not defined PYW_CMD (
    echo.
    echo [错误] 未检测到 Python 3 运行环境。
    echo 请先安装 Python 3.10 或更高版本（勾选 Add Python to PATH），
    echo 然后在当前目录运行：
    echo     pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

if defined PY_CMD (
    %PY_CMD% -c "import PySide6, PIL, numpy" >nul 2>&1
    if errorlevel 1 (
        echo.
        echo [提示] 检测到缺少必要依赖包（PySide6 / Pillow / numpy）。
        echo 请在当前目录运行以下命令完成安装：
        echo     pip install -r requirements.txt
        echo.
        pause
        exit /b 1
    )
)

if defined PYW_CMD (
    start "" %PYW_CMD% "%~dp0app.py" %*
    exit /b 0
)

%PY_CMD% "%~dp0app.py" %*
if errorlevel 1 (
    echo.
    echo [错误] 印章设计大师启动异常，请查看上方提示信息。
    pause
)
endlocal
