"""Read-only indexer for legacy NetSeal fonts, SealIcon PNGs, Templates, and My Seals.

STRICT INVARIANT: This module NEVER writes, modifies, renames, or deletes any
file outside NetSeal-Next. All legacy folders are accessed strictly read-only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
import sys
from typing import Any, Iterator, Optional


def get_legacy_root() -> Path:
    """Resolve the resources root (supports both packaged installer `resources/` and dev workspace)."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "resources")
        candidates.append(exe_dir)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "resources")
            candidates.append(Path(meipass))
    app_dir = Path(__file__).resolve().parent.parent
    candidates.append(app_dir / "resources")
    candidates.append(app_dir.parent)

    for cand in candidates:
        if (cand / "Fonts").is_dir() or (cand / "SealIcon").is_dir() or (cand / "Templates").is_dir():
            return cand
    return app_dir.parent


def get_fonts_dir(root: Optional[Path] = None) -> Path:
    return (root or get_legacy_root()) / "Fonts"


def get_icons_dir(root: Optional[Path] = None) -> Path:
    return (root or get_legacy_root()) / "SealIcon"


def get_templates_dir(root: Optional[Path] = None) -> Path:
    return (root or get_legacy_root()) / "Templates"


def get_my_seals_dir(root: Optional[Path] = None) -> Path:
    return (root or get_legacy_root()) / "My Seals"


def _file_md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Bundled Fonts (../Fonts/)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BundledFontInfo:
    script: str  # "uyghur" | "mongolian" | "tibetan" | "yi" | custom stem
    display_name: str
    file_path: Path
    qt_family: str = ""


_SCRIPT_MATCHERS: list[tuple[str, str, tuple[str, ...]]] = [
    ("uyghur", "维吾尔文字体", ("uighur", "uyghur", "维")),
    ("mongolian", "蒙文图章体", ("蒙", "mongol")),
    ("tibetan", "藏文字体", ("藏", "tibetan")),
    ("yi", "彝文字体", ("彝", "yi")),
]


def _classify_font_script(path: Path) -> tuple[str, str]:
    stem_lower = path.stem.lower()
    for script, display_name, tokens in _SCRIPT_MATCHERS:
        if any(tok in stem_lower for tok in tokens):
            return script, display_name
    return stem_lower, path.stem


def get_bundled_font_files(root: Optional[Path] = None) -> dict[str, Path]:
    """Return mapping of script key -> font file Path without requiring Qt."""
    fonts_dir = get_fonts_dir(root)
    result: dict[str, Path] = {}
    if not fonts_dir.is_dir():
        return result
    for path in sorted(fonts_dir.iterdir()):
        if not path.is_file():
            continue
        if path.suffix.lower() not in {".ttf", ".ttc", ".otf"}:
            continue
        script, _ = _classify_font_script(path)
        result[script] = path
    return result


_PREFERRED_UNICODE_SYSTEM_FONTS: dict[str, tuple[str, str]] = {
    "mongolian": ("Mongolian Baiti", "monbaiti.ttf"),
    "tibetan": ("Microsoft Himalaya", "himalaya.ttf"),
}


def load_bundled_fonts(
    qfont_db: Any = None,
    root: Optional[Path] = None,
) -> dict[str, str]:
    """Auto-load all `.ttf`/`.ttc`/`.TTF` files in `../Fonts/` into Qt's QFontDatabase.

    Legacy `Fonts/蒙文图章体.ttf` (ASCII/Latin-1, internal family `'?????'`) and
    `Fonts/藏文字体.TTF` (Symbol/PUA) are still loaded for legacy `.yzf` fidelity,
    while the returned script map prefers OS Unicode-capable ``Mongolian Baiti``
    and ``Microsoft Himalaya`` when available so Unicode `U+1800`/`U+0F00` input
    renders cleanly. ``uyghur`` (``Microsoft Uighur``) and ``yi`` (``SIL Yi``)
    come directly from `../Fonts/`.

    Args:
        qfont_db: ``PySide6.QtGui.QFontDatabase`` class or instance. If ``None``,
            automatically imports ``PySide6.QtGui.QFontDatabase``.
        root: Optional override for legacy workspace root.

    Returns:
        Mapping of script key (``"uyghur"``, ``"mongolian"``, ``"tibetan"``, ``"yi"``)
        to the recommended Qt font family name.
    """
    if qfont_db is None:
        from PySide6.QtGui import QFontDatabase

        qfont_db = QFontDatabase

    loaded: dict[str, str] = {}
    for script, path in get_bundled_font_files(root).items():
        font_id = qfont_db.addApplicationFont(str(path))
        if font_id >= 0:
            families = qfont_db.applicationFontFamilies(font_id)
            if families:
                loaded[script] = str(families[0])
                continue
        # Fallback to stem if QFontDatabase was invoked before QGuiApplication
        loaded[script] = path.stem

    available_families: set[str] = set()
    if hasattr(qfont_db, "families"):
        try:
            available_families = set(qfont_db.families())
        except Exception:
            available_families = set()

    win_fonts_dir = Path("C:/Windows/Fonts")
    for script, (preferred_family, win_ttf) in _PREFERRED_UNICODE_SYSTEM_FONTS.items():
        if preferred_family in available_families:
            loaded[script] = preferred_family
            continue
        sys_ttf = win_fonts_dir / win_ttf
        if sys_ttf.is_file():
            fid = qfont_db.addApplicationFont(str(sys_ttf))
            if fid >= 0:
                fams = qfont_db.applicationFontFamilies(fid)
                loaded[script] = str(fams[0]) if fams else preferred_family
                continue

    return loaded


def get_script_display_labels(font_map: Optional[dict[str, str]] = None) -> dict[str, str]:
    """Return clean human-readable Chinese labels per minority script (never exposing `'?????'`)."""
    fmap = font_map or {}
    specs = [
        ("uyghur", "维", "维吾尔文", "Microsoft Uighur"),
        ("mongolian", "蒙", "蒙古文", "Mongolian Baiti"),
        ("tibetan", "藏", "藏文", "Microsoft Himalaya"),
        ("yi", "彝", "彝文", "SIL Yi"),
    ]
    labels: dict[str, str] = {}
    for script, tag, zh_name, default_fam in specs:
        labels[script] = f"[{tag}] {zh_name}"
    return labels


_BUNDLED_FONT_ALIASES: dict[str, str] = {
    "microsoft uighur": "uyghur",
    "msuighur": "uyghur",
    "维吾尔文字体": "uyghur",
    "维文": "uyghur",
    "tibetan modern a": "tibetan",
    "藏文字体": "tibetan",
    "藏文": "tibetan",
    "sil yi": "yi",
    "彝文字体": "yi",
    "彝文": "yi",
    "蒙文图章体": "mongolian",
    "蒙文": "mongolian",
    "?????": "mongolian",
}


def resolve_bundled_font_path(
    font_family: str,
    root: Optional[Path] = None,
) -> Optional[Path]:
    """Resolve a Qt family name or Chinese display alias to a bundled TTF/TTC path."""
    key = font_family.strip().lower()
    if not key:
        return None
    files = get_bundled_font_files(root)
    script = _BUNDLED_FONT_ALIASES.get(key)
    if script and script in files:
        return files[script]
    if key in files:
        return files[key]
    for path in files.values():
        if path.stem.lower() == key or path.name.lower() == key:
            return path
    return None


# ---------------------------------------------------------------------------
# SealIcon Library (../SealIcon/)
# ---------------------------------------------------------------------------

_ICON_CATEGORY_META: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "各类党徽": (
        "党徽",
        "党徽样式",
        ("党徽", "党建", "党旗", "党支部", "党委", "镰刀", "锤头", "政党"),
    ),
    "各类五星": (
        "五角星",
        "五角星徽",
        ("五星", "五角星", "红星", "实心星", "空心星", "公章星", "星标", "star"),
    ),
    "各类国徽": (
        "国徽",
        "国徽徽章",
        ("国徽", "徽章", "政府", "机关", "麦穗", "齿轮", "天安门"),
    ),
    "银行金融": (
        "银行金融",
        "金融徽标",
        ("银行", "金融", "财经", "财务", "货币", "人民币", "证券", "保险", "农信", "信用社"),
    ),
    "企业机关": (
        "企业机关",
        "企事业徽标",
        ("企业", "机关", "单位", "工商", "电力", "通信", "医疗", "医院", "卫生", "建筑", "教育", "司法", "公安", "税务"),
    ),
    "交通运输": (
        "交通运输",
        "交通徽标",
        ("交通", "运输", "铁路", "航空", "机场", "海运", "公路", "物流", "邮政"),
    ),
    "各类花边": (
        "花边装饰",
        "花边纹饰",
        ("花边", "边框", "装饰", "纹样", "麦穗", "祥云", "回纹", "齿轮", "圆环"),
    ),
    "动物生肖": (
        "动物生肖",
        "生肖图腾",
        ("动物", "生肖", "十二生肖", "龙", "凤", "虎", "狮", "鹰", "马", "吉祥", "图腾"),
    ),
    "其他徽标": (
        "其他徽标",
        "通用徽标",
        ("其他", "徽标", "图标", "标志", "符号", "盾牌", "印记", "认证", "质检"),
    ),
}


def _strip_alpha_prefix(folder_name: str) -> str:
    return re.sub(r"^[A-Za-z]+", "", folder_name).strip() or folder_name


def _numeric_stem_key(path: Path) -> tuple[int, str]:
    stem = path.stem
    if stem.isdigit():
        return (int(stem), stem)
    m = re.match(r"^(\d+)", stem)
    if m:
        return (int(m.group(1)), stem)
    return (999999, stem)


@dataclass(frozen=True)
class IconAsset:
    id: str
    category: str
    raw_category: str
    display_name: str
    keywords: tuple[str, ...]
    file_path: Path
    relative_path: str
    md5: str

    def matches(self, query: str) -> bool:
        q = query.strip().lower()
        if not q:
            return True
        haystack = " ".join(
            [self.display_name, self.category, self.relative_path, *self.keywords]
        ).lower()
        return all(part in haystack for part in q.split())


@dataclass
class IconScanResult:
    icons: list[IconAsset] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    skipped_duplicates: list[tuple[str, str]] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.icons)

    def __iter__(self) -> Iterator[IconAsset]:
        return iter(self.icons)

    def by_category(self, category: str) -> list[IconAsset]:
        return [icon for icon in self.icons if icon.category == category]

    def search(self, query: str = "", category: Optional[str] = None) -> list[IconAsset]:
        items = self.icons
        if category and category != "全部":
            items = [i for i in items if i.category == category]
        if not query or not query.strip():
            return list(items)
        return [i for i in items if i.matches(query)]


def scan_icons(root: Optional[Path] = None) -> IconScanResult:
    """Index `../SealIcon/` categories, strip A-I prefixes, deduplicate by MD5, and add Chinese search tags."""
    icons_dir = get_icons_dir(root)
    result = IconScanResult()
    if not icons_dir.is_dir():
        return result

    seen_md5: dict[str, str] = {}
    image_exts = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".svg"}

    for cat_dir in sorted((p for p in icons_dir.iterdir() if p.is_dir()), key=lambda p: p.name):
        clean_cat = _strip_alpha_prefix(cat_dir.name)
        if clean_cat not in result.categories:
            result.categories.append(clean_cat)
        short_cat, item_prefix, base_keywords = _ICON_CATEGORY_META.get(
            clean_cat,
            (clean_cat, clean_cat, (clean_cat,)),
        )

        files = sorted(
            (f for f in cat_dir.iterdir() if f.is_file() and f.suffix.lower() in image_exts),
            key=_numeric_stem_key,
        )
        for idx, img_path in enumerate(files, start=1):
            rel = f"{cat_dir.name}/{img_path.name}"
            digest = _file_md5(img_path)
            if digest in seen_md5:
                result.skipped_duplicates.append((rel, seen_md5[digest]))
                continue
            seen_md5[digest] = rel

            num_str = f"{int(img_path.stem):02d}" if img_path.stem.isdigit() else img_path.stem
            display_name = f"{item_prefix} {num_str}"
            keywords = tuple(
                dict.fromkeys(
                    [
                        *base_keywords,
                        clean_cat,
                        short_cat,
                        img_path.stem,
                        num_str,
                        f"{short_cat}{idx}",
                    ]
                )
            )
            result.icons.append(
                IconAsset(
                    id=rel,
                    category=clean_cat,
                    raw_category=cat_dir.name,
                    display_name=display_name,
                    keywords=keywords,
                    file_path=img_path,
                    relative_path=rel,
                    md5=digest,
                )
            )

    return result


# ---------------------------------------------------------------------------
# Legacy Templates (../Templates/) and My Seals (../My Seals/)
# ---------------------------------------------------------------------------

_BROKEN_MIN_BYTES = 16

_DISPLAY_TYPO_FIXES: list[tuple[str, str]] = [
    ("受空号", "受控号"),
    ("带微记", "带徽记"),
    ("微记", "徽记"),
    ("园", "圆"),
    ("（", "("),
    ("）", ")"),
]


def _is_broken_legacy_file(path: Path) -> bool:
    """Detect corrupted <=16-byte or all-zero `.lyz`/`.yzf` stubs (e.g. 4-byte null stubs)."""
    try:
        size = path.stat().st_size
    except OSError:
        return True
    if size <= _BROKEN_MIN_BYTES:
        return True
    try:
        with path.open("rb") as f:
            head = f.read(min(size, 64))
        if all(b == 0 for b in head):
            return True
    except OSError:
        return True
    return False


def _clean_legacy_display_name(raw_stem: str, source: str) -> str:
    """Clean typos and sorting-prefix hacks for UI display ONLY (never touches disk paths)."""
    name = raw_stem.strip()
    for wrong, right in _DISPLAY_TYPO_FIXES:
        name = name.replace(wrong, right)

    # Clean reseller prefixes like "jokey]新定制..." or "jokey ..."
    name = re.sub(r"(?i)^jokey[\]\s_-]*", "定制-", name)

    if source in {"system_template", "common_template"}:
        # Strip leading single letter sorting hack like "A带编码公章"
        name = re.sub(r"^[A-Z](?=[\u4e00-\u9fff])", "", name)
    else:
        # Strip leading single-digit category hack ("1圆公章40" -> "圆公章40"),
        # while preserving actual mm sizes like "38财务章", "40公", "42合同".
        name = re.sub(r"^[1-8](?=[\u4e00-\u9fff])", "", name)
        # Expand terse abbreviations in display labels
        name = re.sub(r"^(\d{2})公(?=$|带)", r"\1mm公章", name)
        name = re.sub(r"^(\d{2})合同(?=$|带)", r"\1mm合同章", name)
        name = re.sub(r"^椭圆发(?=$|\d|\+)", "椭圆发票专用章", name)
        name = re.sub(r"^发专用章", "发票专用章", name)

    name = re.sub(r"\s+", " ", name).strip(" -_")
    return name or raw_stem


def _classify_my_seal_category(raw_stem: str, clean_name: str, in_new_dir: bool) -> tuple[int, str]:
    lower = f"{raw_stem} {clean_name}".lower()
    if any(k in lower for k in ("维", "蒙", "藏", "彝", "uighur", "tibetan", "mongol")):
        return (7, "民族文字")
    if any(k in lower for k in ("香港", "中英", "英文", "双语", "日本")):
        return (6, "涉外/双语")
    if any(k in lower for k in ("发票", "财务", "税")):
        return (2, "财务/发票")
    if any(k in lower for k in ("合同", "公章", "40公", "42合同")):
        return (1, "公章/合同")
    if any(k in lower for k in ("名章", "私章", "扁章", "扁名")):
        return (3, "名章/私章")
    if any(k in lower for k in ("建造师", "工程师", "造价", "监理", "竣工", "出图", "会计师", "cma", "检测", "检验", "合格")):
        return (4, "执业/工程")
    if any(k in lower for k in ("条章", "长方形", "受控", "受空", "日期", "转轮")):
        return (5, "条形/事务")
    if any(k in lower for k in ("演示", "example")):
        return (9, "示例/演示")
    if in_new_dir:
        return (8, "扩展样式")
    return (8, "其他样式")


def _preference_score(path: Path, rel_str: str) -> tuple[int, int, str]:
    """Lower score = better primary representative when deduplicating MD5 matches."""
    stem = path.stem
    penalty = 0
    if re.match(r"^[1-8][\u4e00-\u9fff]", stem):
        penalty += 3
    if any(t in stem for t in ("园", "微记", "受空", "jokey")):
        penalty += 4
    if "新\\" in rel_str or "新/" in rel_str:
        penalty += 2
    if re.search(r"发专用章|椭圆发\d", stem):
        penalty += 2
    return (penalty, len(stem), rel_str)


@dataclass(frozen=True)
class LegacyTemplateAsset:
    id: str
    source: str  # "system_template" | "common_template" | "my_seals"
    category: str
    display_name: str
    raw_name: str
    file_path: Path
    relative_path: str
    extension: str
    size_bytes: int
    md5: str
    sort_key: tuple[int, str]
    keywords: tuple[str, ...]

    def matches(self, query: str) -> bool:
        q = query.strip().lower()
        if not q:
            return True
        haystack = " ".join(
            [self.display_name, self.raw_name, self.category, self.source, *self.keywords]
        ).lower()
        return all(part in haystack for part in q.split())


@dataclass
class LegacyTemplateScanResult:
    templates: list[LegacyTemplateAsset] = field(default_factory=list)
    system_templates: list[LegacyTemplateAsset] = field(default_factory=list)
    my_seals: list[LegacyTemplateAsset] = field(default_factory=list)
    skipped_broken: list[Path] = field(default_factory=list)
    skipped_duplicates: list[tuple[str, str]] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)

    @property
    def skipped_broken_count(self) -> int:
        return len(self.skipped_broken)

    @property
    def skipped_duplicate_count(self) -> int:
        return len(self.skipped_duplicates)

    def __len__(self) -> int:
        return len(self.templates)

    def __iter__(self) -> Iterator[LegacyTemplateAsset]:
        return iter(self.templates)

    def search(
        self,
        query: str = "",
        source: Optional[str] = None,
        category: Optional[str] = None,
    ) -> list[LegacyTemplateAsset]:
        items = self.templates
        if source and source != "all":
            items = [t for t in items if t.source == source]
        if category and category != "全部":
            items = [t for t in items if t.category == category]
        if not query or not query.strip():
            return list(items)
        return [t for t in items if t.matches(query)]


def scan_legacy_templates(root: Optional[Path] = None) -> LegacyTemplateScanResult:
    """Scan `../Templates/` (.lyz) and `../My Seals/` (.yzf) read-only.

    - Filters out corrupted <=16-byte / all-zero files (e.g. the 8 broken stubs in
      `Templates/B常规模板/`) and records them in ``skipped_broken``.
    - Deduplicates exact MD5 duplicates in `My Seals/` (preferring cleaner names)
      and records them in ``skipped_duplicates``.
    - Fixes typos (`园`->`圆`, `微记`->`徽记`, `受空号`->`受控号`) and numeric
      sorting hacks in ``display_name`` only while keeping ``file_path`` untouched.
    """
    result = LegacyTemplateScanResult()
    seen_categories: list[str] = []

    def _register_category(cat: str) -> None:
        if cat not in seen_categories:
            seen_categories.append(cat)

    # 1. Scan ../Templates/
    templates_dir = get_templates_dir(root)
    if templates_dir.is_dir():
        for sub_dir in sorted((p for p in templates_dir.iterdir() if p.is_dir()), key=lambda p: p.name):
            clean_sub = _strip_alpha_prefix(sub_dir.name)
            source = "system_template" if sub_dir.name.startswith("A") else "common_template"
            cat_order = 0 if source == "system_template" else 1
            for path in sorted(sub_dir.iterdir(), key=lambda p: p.name):
                if not path.is_file() or path.suffix.lower() != ".lyz":
                    continue
                if _is_broken_legacy_file(path):
                    result.skipped_broken.append(path)
                    continue
                rel = f"Templates/{sub_dir.name}/{path.name}"
                display = _clean_legacy_display_name(path.stem, source)
                _register_category(clean_sub)
                asset = LegacyTemplateAsset(
                    id=rel,
                    source=source,
                    category=clean_sub,
                    display_name=display,
                    raw_name=path.stem,
                    file_path=path,
                    relative_path=rel,
                    extension=".lyz",
                    size_bytes=path.stat().st_size,
                    md5=_file_md5(path),
                    sort_key=(cat_order, display),
                    keywords=(clean_sub, display, path.stem, "模板", "lyz"),
                )
                result.system_templates.append(asset)
                result.templates.append(asset)

    # 2. Scan ../My Seals/ (deduplicate by MD5, preferring cleaner names)
    my_seals_dir = get_my_seals_dir(root)
    if my_seals_dir.is_dir():
        candidates: list[tuple[Path, str]] = []
        for path in my_seals_dir.rglob("*"):
            if not path.is_file() or path.suffix.lower() != ".yzf":
                continue
            if _is_broken_legacy_file(path):
                result.skipped_broken.append(path)
                continue
            rel = path.relative_to(my_seals_dir).as_posix()
            candidates.append((path, rel))

        # Sort by preference score so cleaner filenames win MD5 deduplication
        candidates.sort(key=lambda item: _preference_score(item[0], item[1]))

        seen_md5: dict[str, str] = {}
        my_seal_assets: list[LegacyTemplateAsset] = []
        for path, rel in candidates:
            digest = _file_md5(path)
            if digest in seen_md5:
                result.skipped_duplicates.append((rel, seen_md5[digest]))
                continue
            seen_md5[digest] = rel

            in_new_dir = rel.startswith("新/")
            display = _clean_legacy_display_name(path.stem, "my_seals")
            cat_order, category = _classify_my_seal_category(path.stem, display, in_new_dir)
            _register_category(category)

            # Natural sort key: category rank + clean name (with numbers zero-padded)
            natural_name = re.sub(r"\d+", lambda m: f"{int(m.group(0)):04d}", display)
            asset = LegacyTemplateAsset(
                id=f"My Seals/{rel}",
                source="my_seals",
                category=category,
                display_name=display,
                raw_name=path.stem,
                file_path=path,
                relative_path=f"My Seals/{rel}",
                extension=".yzf",
                size_bytes=path.stat().st_size,
                md5=digest,
                sort_key=(10 + cat_order, natural_name),
                keywords=(category, display, path.stem, "印章库", "yzf"),
            )
            my_seal_assets.append(asset)

        my_seal_assets.sort(key=lambda a: a.sort_key)
        result.my_seals.extend(my_seal_assets)
        result.templates.extend(my_seal_assets)

    result.categories = seen_categories
    return result
