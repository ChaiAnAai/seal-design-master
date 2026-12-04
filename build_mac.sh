#!/usr/bin/env bash
# 一键构建「印章设计大师」macOS 原生 .app 应用与 .dmg 安装镜像
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VERSION="${APP_VERSION:-1.0.0}"
ARCH="$(uname -m)"
APP_NAME="印章设计大师"
DMG_NAME="SealDesignMaster-v${VERSION}-macos-${ARCH}.dmg"

echo "=== 印章设计大师 macOS 打包构建 (${ARCH}, v${VERSION}) ==="

PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    echo "[错误] 未找到 python3，请先安装 Python 3.10+。" >&2
    exit 1
fi

"$PYTHON_BIN" -c "import PyInstaller" 2>/dev/null || {
    echo "[错误] 未检测到 PyInstaller，请先运行: pip install pyinstaller" >&2
    exit 1
}

# 1. 从 assets/app_icon.png 生成标准多分辨率 macOS AppIcon.icns
BUILD_TMP="$SCRIPT_DIR/build/macos_build"
ICONSET_DIR="$BUILD_TMP/AppIcon.iconset"
ICNS_PATH="$BUILD_TMP/AppIcon.icns"
rm -rf "$BUILD_TMP"
mkdir -p "$ICONSET_DIR"

if [[ -f "assets/app_icon.png" ]] && command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
    echo "[1/4] 正在生成 macOS 高清 .icns 图标..."
    for sz in 16 32 128 256 512; do
        sips -z "$sz" "$sz" "assets/app_icon.png" --out "$ICONSET_DIR/icon_${sz}x${sz}.png" >/dev/null
        dbl=$((sz * 2))
        sips -z "$dbl" "$dbl" "assets/app_icon.png" --out "$ICONSET_DIR/icon_${sz}x${sz}@2x.png" >/dev/null
    done
    iconutil -c icns "$ICONSET_DIR" -o "$ICNS_PATH"
else
    echo "[1/4] 跳过 .icns 生成（未检测到 assets/app_icon.png 或 sips/iconutil）"
    ICNS_PATH=""
fi

# 2. PyInstaller 打包原生 .app bundle（剔除未使用的重型 Qt 模块减小体积）
echo "[2/4] 正在使用 PyInstaller 构建 ${APP_NAME}.app ..."
EXCLUDES=(
    PySide6.QtWebEngineCore PySide6.QtWebEngineWidgets PySide6.QtWebEngineQuick
    PySide6.Qt3DCore PySide6.Qt3DRender PySide6.Qt3DInput PySide6.Qt3DLogic PySide6.Qt3DExtras
    PySide6.QtMultimedia PySide6.QtMultimediaWidgets
    PySide6.QtQuick PySide6.QtQuickWidgets PySide6.QtQuickControls2 PySide6.QtQml
    PySide6.QtCharts PySide6.QtGraphs PySide6.QtDataVisualization
    PySide6.QtBluetooth PySide6.QtNfc PySide6.QtPositioning PySide6.QtSensors
    PySide6.QtSerialPort PySide6.QtSql PySide6.QtNetwork PySide6.QtNetworkAuth
    PySide6.QtWebSockets PySide6.QtWebChannel PySide6.QtTest PySide6.QtDesigner
    PySide6.QtHelp PySide6.QtOpenGL PySide6.QtOpenGLWidgets PySide6.QtPdf PySide6.QtPdfWidgets
    PySide6.QtPrintSupport PySide6.QtSpatialAudio PySide6.QtTextToSpeech
    PySide6.QtVirtualKeyboard PySide6.QtRemoteObjects PySide6.QtScxml PySide6.QtStateMachine
    PySide6.QtDBus PySide6.QtHttpServer PySide6.QtLocation PySide6.QtSvgWidgets
    tkinter unittest pytest matplotlib scipy pandas
)

PYI_ARGS=(
    -m PyInstaller
    --noconfirm
    --clean
    --onedir
    --windowed
    --name "$APP_NAME"
    --osx-bundle-identifier "com.chaianaai.sealdesignmaster"
    --add-data "assets:assets"
    --collect-submodules core
    --collect-submodules ui
)

if [[ -n "$ICNS_PATH" && -f "$ICNS_PATH" ]]; then
    PYI_ARGS+=(--icon "$ICNS_PATH")
fi

for ex in "${EXCLUDES[@]}"; do
    PYI_ARGS+=(--exclude-module "$ex")
done
PYI_ARGS+=(app.py)

"$PYTHON_BIN" "${PYI_ARGS[@]}"

APP_BUNDLE="dist/${APP_NAME}.app"
if [[ ! -d "$APP_BUNDLE" ]]; then
    echo "[错误] 未找到生成的 ${APP_BUNDLE}" >&2
    exit 1
fi

# 写入版本号到 Info.plist 并进行 ad-hoc 签名（Apple Silicon 必需）
PLIST="$APP_BUNDLE/Contents/Info.plist"
if command -v /usr/libexec/PlistBuddy >/dev/null 2>&1 && [[ -f "$PLIST" ]]; then
    /usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString ${VERSION}" "$PLIST" 2>/dev/null \
        || /usr/libexec/PlistBuddy -c "Add :CFBundleShortVersionString string ${VERSION}" "$PLIST"
    /usr/libexec/PlistBuddy -c "Set :CFBundleVersion ${VERSION}" "$PLIST" 2>/dev/null \
        || /usr/libexec/PlistBuddy -c "Add :CFBundleVersion string ${VERSION}" "$PLIST"
    /usr/libexec/PlistBuddy -c "Set :NSHighResolutionCapable true" "$PLIST" 2>/dev/null \
        || /usr/libexec/PlistBuddy -c "Add :NSHighResolutionCapable bool true" "$PLIST"
fi

echo "[3/4] 正在对 ${APP_BUNDLE} 进行本地 ad-hoc 签名..."
codesign --force --deep --sign - "$APP_BUNDLE"

# 4. 制作带 /Applications 快捷方式的压缩 .dmg 镜像
echo "[4/4] 正在制作 ${DMG_NAME} ..."
mkdir -p release
DMG_STAGE="$BUILD_TMP/dmg_stage"
rm -rf "$DMG_STAGE"
mkdir -p "$DMG_STAGE"
cp -R "$APP_BUNDLE" "$DMG_STAGE/"
ln -s /Applications "$DMG_STAGE/Applications"

DMG_OUT="release/${DMG_NAME}"
rm -f "$DMG_OUT"
hdiutil create \
    -volname "$APP_NAME" \
    -srcfolder "$DMG_STAGE" \
    -ov \
    -format UDZO \
    "$DMG_OUT"

echo ""
echo "macOS 打包全部完成！"
ls -lh "$DMG_OUT"
shasum -a 256 "$DMG_OUT"
