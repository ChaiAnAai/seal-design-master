<#
.SYNOPSIS
    一键构建「印章设计大师」独立可执行程序及 Windows 安装包（Inno Setup 6）。
.DESCRIPTION
    严格只读取上级目录中的 Fonts / SealIcon / Templates / My Seals（绝不修改上级目录任何文件），
    自动剔除 8 个损坏的 4 字节旧模板与重复文件后打包进独立安装程序。
#>

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== 印章设计大师 一键打包与安装包构建 ===" -ForegroundColor Cyan

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Error "未找到 python 命令，请先安装 Python 3.10+ 并加入 PATH。"
    exit 1
}

python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Error "未检测到 PyInstaller，请先运行: pip install pyinstaller"
    exit 1
}

# 1. PyInstaller 打包（精简掉未使用的重型 Qt 模块，减小安装包体积）
$excludes = @(
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput", "PySide6.Qt3DLogic", "PySide6.Qt3DExtras",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQuickControls2", "PySide6.QtQml",
    "PySide6.QtCharts", "PySide6.QtGraphs", "PySide6.QtDataVisualization",
    "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtPositioning", "PySide6.QtSensors",
    "PySide6.QtSerialPort", "PySide6.QtSql", "PySide6.QtNetwork", "PySide6.QtNetworkAuth",
    "PySide6.QtWebSockets", "PySide6.QtWebChannel", "PySide6.QtTest", "PySide6.QtDesigner",
    "PySide6.QtHelp", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "PySide6.QtPrintSupport", "PySide6.QtSpatialAudio", "PySide6.QtTextToSpeech",
    "PySide6.QtVirtualKeyboard", "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtStateMachine",
    "PySide6.QtDBus", "PySide6.QtHttpServer", "PySide6.QtLocation", "PySide6.QtSvgWidgets",
    "tkinter", "unittest", "pytest", "matplotlib", "scipy", "pandas"
)

$argsList = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--onedir",
    "--windowed",
    "--name", "印章设计大师",
    "--icon", "assets\app_icon.ico",
    "--add-data", "assets;assets",
    "--collect-submodules", "core",
    "--collect-submodules", "ui",
    "--hidden-import", "win32clipboard",
    "--hidden-import", "win32com.client",
    "--hidden-import", "pythoncom",
    "--hidden-import", "pywintypes"
)
foreach ($ex in $excludes) {
    $argsList += @("--exclude-module", $ex)
}
$argsList += "app.py"

Write-Host "[1/3] 正在执行 PyInstaller 打包..." -ForegroundColor Green
& python @argsList
if ($LASTEXITCODE -ne 0) {
    Write-Error "PyInstaller 打包失败。"
    exit $LASTEXITCODE
}

# 2. 只读挑选干净素材复制到 dist\印章设计大师\resources\（跳过损坏模板与重复文件）
Write-Host "[2/3] 正在整理内置字体、徽标与有效模板资源..." -ForegroundColor Green
$pyStage = @'
import shutil, sys
from pathlib import Path

root_dir = Path(sys.argv[1])
sys.path.insert(0, str(root_dir))
from core.assets import (
    get_fonts_dir,
    get_icons_dir,
    get_my_seals_dir,
    get_templates_dir,
    scan_icons,
    scan_legacy_templates,
)

dist_app = root_dir / "dist" / "印章设计大师"
dist_res = dist_app / "resources"
if dist_res.exists():
    shutil.rmtree(dist_res)

src_fonts = get_fonts_dir()
font_count = 0
if src_fonts.is_dir():
    dst_fonts = dist_res / "Fonts"
    dst_fonts.mkdir(parents=True, exist_ok=True)
    for f in src_fonts.iterdir():
        if f.is_file() and f.suffix.lower() in (".ttf", ".ttc", ".otf"):
            shutil.copy2(f, dst_fonts / f.name)
            font_count += 1

src_icons = get_icons_dir()
icon_scan = scan_icons()
for asset in icon_scan.icons:
    rel = asset.file_path.relative_to(src_icons)
    dst = dist_res / "SealIcon" / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(asset.file_path, dst)

src_root = src_fonts.parent
tpl_scan = scan_legacy_templates()
for t in tpl_scan.templates:
    rel = t.file_path.relative_to(src_root)
    dst = dist_res / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(t.file_path, dst)

dst_assets = dist_app / "assets"
dst_assets.mkdir(parents=True, exist_ok=True)
for fn in ("app_icon.ico", "app_icon.png"):
    src_a = root_dir / "assets" / fn
    if src_a.is_file():
        shutil.copy2(src_a, dst_assets / fn)

print(f"Curated resources ready: fonts={font_count}, icons={len(icon_scan.icons)}, templates={len(tpl_scan.templates)}")
'@
$pyStage | python - "$PSScriptRoot"
if ($LASTEXITCODE -ne 0) {
    Write-Error "内置资源整理失败。"
    exit $LASTEXITCODE
}

# 3. 使用 Inno Setup 6 编译单文件 Windows 安装包
$iscc = @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Get-Command ISCC -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

if (-not $iscc) {
    Write-Warning "未检测到 Inno Setup 6 (ISCC.exe)，已生成绿色目录版：dist\印章设计大师\印章设计大师.exe"
    exit 0
}

Write-Host "[3/3] 正在使用 Inno Setup 6 编译单文件安装包..." -ForegroundColor Green
& $iscc /Q "installer.iss"
if ($LASTEXITCODE -ne 0) {
    Write-Error "Inno Setup 安装包编译失败。"
    exit $LASTEXITCODE
}

# 清理中间临时 build 目录与 spec 文件
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue "$PSScriptRoot\build"
Remove-Item -Force -ErrorAction SilentlyContinue "$PSScriptRoot\印章设计大师.spec"

$outExe = Join-Path $PSScriptRoot "release\印章设计大师_安装程序_v1.0.exe"
$sizeMb = [math]::Round((Get-Item $outExe).Length / 1MB, 2)
Write-Host ""
Write-Host "打包与安装包制作全部完成！" -ForegroundColor Cyan
Write-Host "独立安装包：$outExe ($sizeMb MB)" -ForegroundColor Green
Write-Host "绿色免装版：$PSScriptRoot\dist\印章设计大师\印章设计大师.exe" -ForegroundColor Gray
