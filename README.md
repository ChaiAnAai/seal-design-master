# 印章设计大师 (seal-design-master)

基于 **PySide6 (Qt6)** 构建的现代化、高 DPI、毫米级矢量印章设计工作室（NetSeal-Next 全新重构开源版）。面向个人艺术章创作、藏书印、文创闲章设计及环形排版学习，提供纯本地离线运行的高清矢量设计、一键印泥做旧、防伪边纹与 Word / WPS 透明盖章能力。

> **合规声明**：本软件为纯本地离线平面图形工具，导出的 PNG / SVG 文件仅作为普通图像，**不具备法定电子签章效力**。请严格遵守国家法律法规，仅用于个人艺术创作、书法篆刻/平面排版学习及合法授权的设计打样，**严禁用于伪造或变造任何国家机关、企业、事业单位或其他组织的公章与专用章**。详见首次启动时的《用户使用协议与合法合规承诺书》。

---

## 界面预览

![印章设计大师主工作区 — 毫米级矢量画布、一键印泥做旧与防伪边纹](docs/screenshots/02-studio-aging.png)

| 精选模板墙（15 套标准毫米预设） | 600 DPI 透明图导出 & Word / WPS 一键盖章 |
| :---: | :---: |
| ![精选模板墙](docs/screenshots/01-welcome-gallery.png) | ![透明图导出与 Word 一键盖章](docs/screenshots/03-export-word.png) |
| **毫米级矢量工作室（极速改字 / 做旧 / 防伪纹）** | **民族文字双语排版 & 维/蒙/藏/彝浮动软键盘** |
| ![主编辑工作区](docs/screenshots/02-studio-aging.png) | ![民族文字双语与软键盘](docs/screenshots/04-minority-bilingual.png) |

---

## 核心亮点

- **毫米级矢量画布与原位编辑**：实时毫米标尺、透明棋盘底纹、滚轮自由缩放、拖拽定位、参考底图叠放（支持透明度/缩放/旋转/置顶且绝不混入导出），支持**双击画布文字原位编辑**。
- **开箱即用标准毫米预设墙**：内置圆形、带编码圆章、椭圆、方形竖排、条形、中英双语以及维/藏/蒙双语等多套标准毫米预设，配备欢迎模板墙与 5 步交互式新手引导。
- **一键印泥做旧 & 边线防伪纹**：勾选「一键做旧」即刻呈现渗墨、纸纹颗粒、斑点与划痕仿真效果，支持独立开关边线防伪缺口纹与随机纹理种子。
- **600 DPI 透明 PNG & SVG 矢量导出**：默认 600 DPI 透明背景并写入精确 `pHYs` 物理毫米元数据；按 `Ctrl+Shift+C` 复制后直接在 Word / WPS 中 `Ctrl+V` 即可按真实尺寸叠加在正文上方，并支持 Windows COM 一键直插（浮于文字上方）。
- **4 种民族文字软键盘**：内置维吾尔文（自动 RTL 排版）、传统蒙古文（支持竖排）、藏文、彝文浮动输入键盘，完整呈现真实字形与 Unicode 名称提示。
- **只读兼容旧版 `.yzf` / `.lyz` 资源库**：若同级 `resources/` 或上级目录存在 `Fonts`、`SealIcon`、`Templates`、`My Seals`，将自动以严格只读模式解析兼容（自动跳过损坏空桩并按 MD5 去重），绝不修改任何原文件。

---

## 下载与快速开始

### 方式一：直接下载免环境安装包（推荐，支持 Windows & macOS）

前往本仓库的 **[Releases v1.0.0](https://github.com/ChaiAnAai/seal-design-master/releases/tag/v1.0.0)** 页面选择对应系统下载，无需预装 Python 环境：

| 平台与芯片 | 安装包文件 | 大小 | 下载直链 |
| :--- | :--- | :---: | :--- |
| **Windows 10 / 11 (64 位)** | `SealDesignMaster-Setup-v1.0.0-win64.exe` | 50.5 MB | [下载 Windows 安装包](https://github.com/ChaiAnAai/seal-design-master/releases/download/v1.0.0/SealDesignMaster-Setup-v1.0.0-win64.exe) |
| **macOS (Apple Silicon M1/M2/M3/M4)** | `SealDesignMaster-v1.0.0-macos-arm64.dmg` | 53.2 MB | [下载 Mac (Apple Silicon)](https://github.com/ChaiAnAai/seal-design-master/releases/download/v1.0.0/SealDesignMaster-v1.0.0-macos-arm64.dmg) |
| **macOS (Intel x86_64)** | `SealDesignMaster-v1.0.0-macos-x86_64.dmg` | 59.0 MB | [下载 Mac (Intel)](https://github.com/ChaiAnAai/seal-design-master/releases/download/v1.0.0/SealDesignMaster-v1.0.0-macos-x86_64.dmg) |

> **macOS 首次打开提示**：打开 `.dmg` 后将「印章设计大师.app」拖入 `Applications` 文件夹。由于开源版本未经过 Apple 付费开发者公证，首次双击若提示“无法验证开发者”或“已损坏”，请打开终端执行一次以下命令解除隔离属性即可正常运行：
> ```bash
> xattr -cr /Applications/印章设计大师.app
> ```

### 方式二：从源码运行（Windows / macOS / Linux）

环境要求：Python 3.10+（推荐 Python 3.12）

```bash
git clone https://github.com/ChaiAnAai/seal-design-master.git
cd seal-design-master
pip install -r requirements.txt
python app.py
```

Windows 用户也可直接双击根目录下的 `启动印章设计大师.bat`（无黑框后台启动）。

启动时可直接指定打开的项目或旧版模板：

```powershell
python app.py --file "path/to/your_seal.json"
```

---

## 常用快捷键

| 快捷键 | 功能说明 |
| :--- | :--- |
| `Ctrl+N` | 新建标准 42mm 圆形章 |
| `Ctrl+O` | 打开 `.json` 项目或旧版 `.yzf` / `.lyz` 模板 |
| `Ctrl+S` / `Ctrl+Shift+S` | 保存项目 / 另存为 `.json` |
| `Ctrl+E` | 打开导出图片与 Word / WPS 盖章对话框 |
| `Ctrl+Shift+C` | 一键复制 600 DPI 透明 PNG 到剪贴板 |
| `Ctrl+Z` | 撤销上一步编辑 |
| `Ctrl+Y` / `Ctrl+Shift+Z` | 重做 |
| `Del` | 删除当前选中的文字、徽标或分割线 |
| `Ctrl+=` / `Ctrl+-` | 放大 / 缩小画布（亦支持鼠标滚轮直接缩放） |
| `Ctrl+0` / `Ctrl+1` | 适合窗口 / 实际比例 100% |
| `Ctrl+K` | 打开民族文字浮动软键盘（蒙/藏/维/彝） |
| `F1` | 打开使用指南与快捷键说明 |

---

## Word / WPS / Pages 一键透明盖章

1. 设计完成后按 **`Ctrl+Shift+C`**（macOS 为 **`⌘+Shift+C`**，或点击工具栏「复制透明图到 Word/WPS」）。
2. 切换到 Word、WPS 或 macOS Pages 文档，按 **`Ctrl+V`**（macOS 为 **`⌘+V`**）粘贴，图片将保持透明背景与精确物理毫米尺寸。
3. Windows 用户若已打开 Word / WPS 文档，也可在「导出对话框」或「工具」菜单中点击 **「一键插入当前 Word / WPS」**，自动以「浮于文字上方」环绕方式精确落章。

---

## 项目结构

```text
seal-design-master/
├── app.py                   # 应用入口与合规门禁初始化
├── assets/                  # 应用图标资源
├── core/                    # 核心引擎：数据模型、矢量渲染、做旧/导出、旧版解析与资产索引
├── ui/                      # PySide6 界面：画布、属性检查器、素材面板、欢迎墙、民族软键盘等
├── tests/                   # 自动化测试套件（pytest）
├── build_exe.ps1            # Windows PyInstaller + Inno Setup 6 一键打包脚本
├── build_mac.sh             # macOS PyInstaller + hdiutil 一键打包 .app / .dmg 脚本
├── installer.iss            # Inno Setup 6 安装包配置脚本
├── requirements.txt         # Python 依赖清单
└── 启动印章设计大师.bat      # Windows 无黑框快速启动脚本
```

---

## 开发、测试与打包

- **运行自动化测试**：
  ```powershell
  pytest tests
  ```
  > 注：针对旧版 `.yzf`/`.lyz` 语料库的兼容性测试在未放置外部旧版资源目录时会自动跳过，核心渲染、导出、合规弹窗与 UI 测试均可在纯净源码环境下独立通过。

- **自行打包 Windows 独立安装程序**：
  需预先安装 `pyinstaller` 及 [Inno Setup 6](https://jrsoftware.org/isinfo.php)：
  ```powershell
  pip install pyinstaller
  powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
  ```

- **自行打包 macOS `.app` 与 `.dmg` 镜像**：
  ```bash
  pip install -r requirements.txt pyinstaller
  chmod +x build_mac.sh
  ./build_mac.sh
  ```
  本仓库同时内置 [GitHub Actions 工作流](.github/workflows/release-macos.yml)，支持云端自动测试并同步构建 Apple Silicon (`arm64`) 与 Intel (`x86_64`) 双架构 `.dmg` 镜像。

---

## 开源协议

本项目采用 **[MIT License](./LICENSE)** 开源协议。
