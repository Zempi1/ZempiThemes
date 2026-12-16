import argparse
import base64
import colorsys
import datetime
import io
import json
import math
import os
import re
import urllib.request
import zipfile
import zlib
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    Image = None

TRANSLIT = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e',
    'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
    'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'shch',
    'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya'
}

MIME_TO_EXT = {
    'image/png': '.png',
    'image/jpeg': '.jpg',
    'image/jpg': '.jpg',
    'image/webp': '.webp',
    'image/gif': '.gif',
    'image/bmp': '.bmp'
}

IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp')
MAX_EMBEDDED_BYTES = 14 * 1024 * 1024

PALETTE_LABELS = {
    'obsidian_bw': 'Ч/Б Обсидиан',
    'crimson': 'Алый Обсидиан',
    'cobalt': 'Сапфировый лёд',
    'amethyst': 'Сумеречный аметист',
    'amber_dusk': 'Янтарный сумрак',
    'silver_frost': 'Холодное серебро',
    'light_white': 'Белая тема',
    'win_system': 'Цвет Windows',
}

VALID_FONTS = {
    'Segoe UI', 'Bahnschrift', 'Segoe UI Variable Display',
    'Cascadia Code', 'Corbel', 'Consolas'
}


def slugify(text: str) -> str:
    s = ''.join(TRANSLIT.get(ch, ch) for ch in text.lower())
    s = re.sub(r'[^a-z0-9]+', '_', s).strip('_')
    return s[:40] or 'custom_theme'


def clean_field(value: str | None) -> str:
    if not value:
        return ''
    trimmed = value.strip()
    if trimmed.lower() in ('_no response_', 'none', 'нет'):
        return ''
    return trimmed


def parse_issue_sections(body: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current_key = None
    lines: list[str] = []
    for line in (body or '').splitlines():
        if line.startswith('### '):
            if current_key is not None:
                sections[current_key] = '\n'.join(lines).strip()
            current_key = line[4:].strip().lower()
            lines = []
        else:
            lines.append(line)
    if current_key is not None:
        sections[current_key] = '\n'.join(lines).strip()
    return sections


def find_section(sections: dict[str, str], *prefixes: str) -> str:
    for prefix in prefixes:
        if prefix in sections:
            val = clean_field(sections[prefix])
            if val:
                return val
    for k, v in sections.items():
        for prefix in prefixes:
            if k.startswith(prefix):
                val = clean_field(v)
                if val:
                    return val
    return ''


def download_url(url: str) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={'User-Agent': 'ZempiThemes-Publisher/2.0'})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = resp.read()
        ctype = (resp.headers.get('Content-Type') or '').split(';')[0].strip().lower()
        return data, ctype


def decode_share_code(code: str) -> dict | None:
    prefix = 'ZEMPI1:'
    idx = code.upper().find(prefix)
    if idx < 0:
        return None
    token = re.split(r'\s+', code[idx + len(prefix):].strip())[0]
    b64 = token.replace('-', '+').replace('_', '/')
    mod = len(b64) % 4
    if mod:
        b64 += '=' * (4 - mod)
    raw_compressed = base64.b64decode(b64)
    text = zlib.decompress(raw_compressed, -zlib.MAX_WBITS).decode('utf-8')

    if text.startswith('v2|'):
        p = text.split('|')
        if len(p) < 13:
            return None
        flags = int(p[8]) if p[8].isdigit() else 48
        sound_map = {'W': 'WarningsOnly', 'O': 'Off', 'A': 'All'}
        return {
            'formatVersion': 2,
            'themeId': p[1] or 'obsidian_bw',
            'backgroundPreset': p[2] or 'none',
            'backgroundFitMode': 'Fill',
            'customWallpaperId': p[3] or None,
            'customWallpaperName': p[4] or None,
            'fontFamilyName': p[5] or 'Segoe UI',
            'glassOpacity': round(max(0.0, min(1.0, int(p[6]) / 100.0)), 2),
            'backgroundDim': round(max(0.0, min(1.0, int(p[7]) / 100.0)), 2),
            'pureTransparentMode': bool(flags & 1),
            'autoMatchTheme': bool(flags & 2),
            'syncThemeWithWindows': bool(flags & 4),
            'enablePhotoLiveEffect': bool(flags & 8),
            'pauseAnimationInTray': bool(flags & 16),
            'autoPauseLiveInGame': bool(flags & 32),
            'soundMode': sound_map.get(p[9], 'All'),
            'soundVolume': round(max(0.0, min(1.0, int(p[10]) / 100.0)), 2),
            'animationQuality': p[11] or '1080p',
            'animationFps': int(p[12]) if p[12].isdigit() else 30,
            'name': p[13] if len(p) > 13 and p[13] else 'Тема Zempi'
        }

    obj = json.loads(text)
    return normalize_pkg_keys(obj)


def normalize_pkg_keys(obj: dict) -> dict:
    out = {}
    for k, v in obj.items():
        lk = k[0].lower() + k[1:] if k else k
        out[lk] = v
    return out


def extract_image_urls(body: str) -> list[str]:
    urls: list[str] = []
    patterns = [
        r'!\[[^\]]*\]\((https://[^\s)]+)\)',
        r'<img[^>]+src=["\'](https://[^"\']+)["\']',
        r'(https://github\.com/user-attachments/assets/[^\s)\]">]+)',
        r'(https://github\.com/user-attachments/files/[^\s)\]">]+\.(?:png|jpg|jpeg|webp|gif|bmp)(?:\?[^\s)\]">]*)?)'
    ]
    for pat in patterns:
        for m in re.finditer(pat, body or '', re.IGNORECASE):
            u = m.group(1)
            if u not in urls:
                urls.append(u)
    return urls


def extract_submission_package(body: str) -> tuple[dict | None, bytes | None, str | None, str | None]:
    # 1. Try file attachments (.json / .zempi.json / .zip)
    file_urls = re.findall(r'https://github\.com/user-attachments/files/[^\s)\]">]+', body or '')
    for url in file_urls:
        try:
            raw, ctype = download_url(url)
            if ctype.startswith('image/') or url.lower().endswith(IMAGE_EXTS):
                ext = MIME_TO_EXT.get(ctype, Path(url.split('?')[0]).suffix.lower() or '.jpg')
                return None, raw, ext, None
            if url.lower().endswith('.zip'):
                with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                    for name in zf.namelist():
                        if name.lower().endswith(('.json', '.zempi', '.zempi-theme')):
                            return normalize_pkg_keys(json.loads(zf.read(name).decode('utf-8-sig'))), None, None, None
            else:
                return normalize_pkg_keys(json.loads(raw.decode('utf-8-sig'))), None, None, None
        except Exception:
            continue

    # 2. Try embedded raw JSON block in body
    json_match = re.search(r'\{[\s\S]*?"[Tt]hemeId"[\s\S]*?\}', body or '')
    if json_match:
        try:
            return normalize_pkg_keys(json.loads(json_match.group(0))), None, None, None
        except Exception:
            pass

    # 3. Try share code ZEMPI1:...
    pkg = decode_share_code(body or '')
    if pkg:
        return pkg, None, None, None

    # 4. Try plain image upload (1-step background submission without .zempi.json!)
    for img_url in extract_image_urls(body or ''):
        try:
            raw, ctype = download_url(img_url)
            if ctype.startswith('image/') or len(raw) > 256:
                ext = MIME_TO_EXT.get(ctype, '.jpg')
                if ext not in IMAGE_EXTS:
                    ext = '.jpg'
                return None, raw, ext, None
        except Exception:
            continue

    return None, None, None, 'Не найден файл .zempi.json, код ZEMPI1:... или картинка фона.'


def analyze_image_bytes(img_bytes: bytes) -> dict:
    info = {
        'brightness_label': 'тёмный фон',
        'contrast_label': 'мягкий контраст',
        'color_label': 'сбалансированные оттенки',
        'temp_label': 'нейтральная палитра',
        'suggested_theme_id': 'obsidian_bw',
        'suggested_dim': 0.28,
        'is_dark': True,
    }
    if Image is None or not img_bytes:
        return info

    try:
        with Image.open(io.BytesIO(img_bytes)) as im:
            rgb = im.convert('RGB').resize((64, 64), Image.Resampling.BILINEAR)
            pixels = list(rgb.getdata())
    except Exception:
        return info

    if not pixels:
        return info

    lums: list[float] = []
    hue_weights: dict[str, float] = {
        'red': 0.0, 'pink': 0.0, 'amber': 0.0, 'green': 0.0,
        'cyan': 0.0, 'blue': 0.0, 'purple': 0.0
    }
    sat_sum = 0.0
    warm_score = 0.0
    cool_score = 0.0

    for r, g, b in pixels:
        rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
        lum = 0.2126 * rf + 0.7152 * gf + 0.0722 * bf
        lums.append(lum)
        h, s, v = colorsys.rgb_to_hsv(rf, gf, bf)
        sat_sum += s
        if s >= 0.16 and v >= 0.10:
            deg = h * 360.0
            w = s * (0.4 + 0.6 * v)
            if deg < 22 or deg >= 342:
                hue_weights['red'] += w
                warm_score += w
            elif deg < 55:
                hue_weights['amber'] += w
                warm_score += w
            elif deg < 155:
                hue_weights['green'] += w
                cool_score += w * 0.4
            elif deg < 195:
                hue_weights['cyan'] += w
                cool_score += w
            elif deg < 252:
                hue_weights['blue'] += w
                cool_score += w
            elif deg < 305:
                hue_weights['purple'] += w
                cool_score += w * 0.5
            else:
                hue_weights['pink'] += w
                warm_score += w * 0.6

    n = len(lums)
    mean_lum = sum(lums) / n
    var_lum = sum((x - mean_lum) ** 2 for x in lums) / n
    std_lum = math.sqrt(var_lum)
    mean_sat = sat_sum / n

    if mean_lum < 0.28:
        info['brightness_label'] = 'тёмный атмосферный фон'
        info['suggested_dim'] = 0.22
        info['is_dark'] = True
    elif mean_lum < 0.58:
        info['brightness_label'] = 'сбалансированный фон'
        info['suggested_dim'] = 0.36
        info['is_dark'] = True
    else:
        info['brightness_label'] = 'светлый фон'
        info['suggested_dim'] = 0.48
        info['is_dark'] = False

    if std_lum > 0.24:
        info['contrast_label'] = 'высокий контраст'
    elif std_lum > 0.14:
        info['contrast_label'] = 'выраженный контраст'
    else:
        info['contrast_label'] = 'мягкие переходы'

    top_bucket, top_weight = max(hue_weights.items(), key=lambda kv: kv[1])
    if mean_sat < 0.12 or top_weight < n * 0.03:
        info['color_label'] = 'монохром и графит'
        info['temp_label'] = 'ч/б минимализм'
        info['suggested_theme_id'] = 'light_white' if not info['is_dark'] else 'obsidian_bw'
    else:
        color_map = {
            'pink': ('розовые и сакуровые оттенки', 'crimson'),
            'red': ('алые и рубиновые тона', 'crimson'),
            'amber': ('тёплые янтарные и золотые тона', 'amber_dusk'),
            'green': ('изумрудные и лесные оттенки', 'silver_frost'),
            'cyan': ('холодные бирюзовые тона', 'cobalt'),
            'blue': ('глубокие сапфировые тона', 'cobalt'),
            'purple': ('фиолетовые и аметистовые оттенки', 'amethyst'),
        }
        info['color_label'], info['suggested_theme_id'] = color_map[top_bucket]
        if warm_score > cool_score * 1.25:
            info['temp_label'] = 'тёплая атмосфера'
        elif cool_score > warm_score * 1.25:
            info['temp_label'] = 'прохладная атмосфера'
        else:
            info['temp_label'] = 'сбалансированная палитра'

    return info


def build_auto_description(pkg: dict, img_bytes: bytes | None) -> str:
    glass_pct = round(max(0.0, min(1.0, float(pkg.get('glassOpacity', 0.78)))) * 100)
    pure = bool(pkg.get('pureTransparentMode', False))
    glass_str = f'чистое стекло {glass_pct}%' if pure else f'матовое стекло {glass_pct}%'
    palette_str = PALETTE_LABELS.get(pkg.get('themeId', 'obsidian_bw'), 'Ч/Б Обсидиан')
    font_str = pkg.get('fontFamilyName', 'Segoe UI')

    if img_bytes:
        analysis = analyze_image_bytes(img_bytes)
        return (
            f"{analysis['brightness_label'].capitalize()} ({analysis['color_label']}, "
            f"{analysis['contrast_label']}), {glass_str}, палитра {palette_str}, шрифт {font_str}"
        )

    bg = str(pkg.get('backgroundPreset', 'none'))
    if bg == 'transparent_glass':
        return f"Прозрачность поверх рабочего стола ({glass_str}), палитра {palette_str}, шрифт {font_str}"
    return f"Лаконичное оформление ({glass_str}), палитра {palette_str}, шрифт {font_str}"


def build_package_from_image(theme_name: str, author: str, img_bytes: bytes, ext: str) -> dict:
    analysis = analyze_image_bytes(img_bytes)
    b64 = base64.b64encode(img_bytes).decode('ascii') if len(img_bytes) <= MAX_EMBEDDED_BYTES else None
    preview_b64 = b64
    if preview_b64 is None and Image is not None:
        try:
            with Image.open(io.BytesIO(img_bytes)) as im:
                thumb = im.convert('RGB')
                thumb.thumbnail((1280, 720), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                thumb.save(buf, format='JPEG', quality=88)
                preview_b64 = base64.b64encode(buf.getvalue()).decode('ascii')
        except Exception:
            preview_b64 = None

    return {
        'formatVersion': 1,
        'name': theme_name,
        'author': author,
        'themeId': analysis['suggested_theme_id'],
        'backgroundPreset': 'custom',
        'backgroundFitMode': 'Fill',
        'fontFamilyName': 'Segoe UI',
        'glassOpacity': 0.74,
        'backgroundDim': analysis['suggested_dim'],
        'pureTransparentMode': True,
        'autoMatchTheme': False,
        'syncThemeWithWindows': False,
        'soundMode': 'All',
        'soundVolume': 0.55,
        'enablePhotoLiveEffect': False,
        'pauseAnimationInTray': True,
        'autoPauseLiveInGame': True,
        'animationQuality': '1080p',
        'animationFps': 30,
        'previewImageExtension': '.jpg' if preview_b64 and not b64 else ext,
        'previewImageBase64': preview_b64,
        'customWallpaperName': slugify(theme_name),
        'customWallpaperExtension': ext if b64 else None,
        'customWallpaperBase64': b64,
    }


def sanitize_package(pkg: dict, theme_name: str, author: str) -> dict:
    out = dict(pkg)
    out['formatVersion'] = int(out.get('formatVersion') or 1)
    out['name'] = theme_name
    out['author'] = author
    out['themeId'] = str(out.get('themeId') or 'obsidian_bw')
    out['backgroundPreset'] = str(out.get('backgroundPreset') or 'none')
    out['backgroundFitMode'] = 'Fill'
    font = str(out.get('fontFamilyName') or 'Segoe UI')
    out['fontFamilyName'] = font if font in VALID_FONTS else 'Segoe UI'
    out['glassOpacity'] = round(max(0.0, min(1.0, float(out.get('glassOpacity', 0.80)))), 2)
    out['backgroundDim'] = round(max(0.0, min(1.0, float(out.get('backgroundDim', 0.42)))), 2)
    out['pureTransparentMode'] = bool(out.get('pureTransparentMode', False))
    out['autoMatchTheme'] = bool(out.get('autoMatchTheme', False))
    out['syncThemeWithWindows'] = bool(out.get('syncThemeWithWindows', False))
    sound = str(out.get('soundMode') or 'All')
    out['soundMode'] = sound if sound in ('All', 'WarningsOnly', 'Off') else 'All'
    out['soundVolume'] = round(max(0.0, min(1.0, float(out.get('soundVolume', 0.65)))), 2)
    out['enablePhotoLiveEffect'] = bool(out.get('enablePhotoLiveEffect', False))
    out['pauseAnimationInTray'] = bool(out.get('pauseAnimationInTray', True))
    out['autoPauseLiveInGame'] = bool(out.get('autoPauseLiveInGame', True))
    qual = str(out.get('animationQuality') or '1080p')
    out['animationQuality'] = qual if qual in ('720p', '900p', '1080p', 'Native') else '1080p'
    fps = int(out.get('animationFps') or 30)
    out['animationFps'] = fps if fps in (15, 24, 30, 60) else 30
    return out


def regenerate_readme(catalog: dict, repo_root: Path) -> None:
    themes = catalog.get('themes', [])
    cards_rows: list[str] = []
    for t in themes:
        tid = t.get('id', '')
        name = t.get('name', tid)
        author = t.get('author', 'Zempi')
        desc = (t.get('description') or '').replace('|', '—').replace('\n', ' ')
        palette = PALETTE_LABELS.get(t.get('themeId', 'obsidian_bw'), t.get('themeId', ''))
        font = t.get('fontFamilyName', 'Segoe UI')
        glass = f"{round(float(t.get('glassOpacity', 0.8)) * 100)}%"
        mode = 'Стекло' if t.get('pureTransparentMode') else 'Матовый'

        preview_cell = '_Без фото_'
        theme_dir = repo_root / 'themes' / tid
        if theme_dir.exists():
            for ext in IMAGE_EXTS:
                cand = theme_dir / f'preview{ext}'
                if cand.exists():
                    preview_cell = f'<img src="./themes/{tid}/preview{ext}" width="210" alt="{name}"/>'
                    break

        preset_file = theme_dir / 'theme.zempi.json'
        if preset_file.exists():
            dl_link = f'[Скачать `.zempi.json`](./themes/{tid}/theme.zempi.json)'
        else:
            dl_link = 'Встроена в приложение'

        cards_rows.append(
            f"| {preview_cell} | **{name}**<br/>Автор: `{author}`<br/>{dl_link} | {desc} | {palette} · {mode} {glass} · `{font}` |"
        )

    table_body = '\n'.join(cards_rows) if cards_rows else '| — | Пока нет тем | — | — |'
    updated = catalog.get('updatedAt') or datetime.date.today().isoformat()

    readme = f"""# Zempi Themes — Каталог тем Zempi Optimization

Готовые темы оформления (цвета, стекло, шрифты, звуки и живые/статичные фоны) с установкой в **1 клик**.

## Как установить или выложить тему (за 15 секунд)

1. **Поставить готовую тему:** в **Zempi Optimization → Темы → Каталог сообщества** нажмите **Обновить с GitHub** и кликните **Применить** на нужной карточке.
2. **Выложить свою тему в 1 шаг:** нажмите **Выложить на GitHub** в программе (или [откройте форму](https://github.com/Zempi1/ZempiThemes/issues/new?template=submit-theme.yml)) и перетащите туда файл **`.zempi.json`** или **обычную картинку фона** (`.png`/`.jpg`).
3. **Авто-описание и публикация:** если оставить описание пустым, бот сам проанализирует цвета и яркость фона, соберёт папку `themes/<id>/` и обновит каталог за ~20 секунд.

---

## Галерея сообщества ({len(themes)} тем · обновлено {updated})

| Превью | Тема | Описание | Стиль и стекло |
| :---: | :--- | :--- | :--- |
{table_body}

---

> Каждая тема хранится в одной папке [`themes/<id>/`](./themes) (`theme.zempi.json` + `preview.*`), а приложение загружает индекс из [`themes-catalog.json`](./themes-catalog.json).
"""
    (repo_root / 'README.md').write_text(readme, encoding='utf-8')


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--regen-readme', action='store_true')
    args = parser.parse_args()

    repo_root = Path('.').resolve()
    catalog_path = repo_root / 'themes-catalog.json'
    if catalog_path.exists():
        catalog = json.loads(catalog_path.read_text(encoding='utf-8-sig'))
    else:
        catalog = {'catalogVersion': 2, 'updatedAt': '', 'themes': []}

    if args.regen_readme:
        regenerate_readme(catalog, repo_root)
        print(f"Regenerated README.md ({len(catalog.get('themes', []))} themes)")
        return 0

    body = os.environ.get('ISSUE_BODY', '')
    issue_num = os.environ.get('ISSUE_NUMBER', '0')
    issue_user = os.environ.get('ISSUE_USER', 'Zempi')
    issue_title = os.environ.get('ISSUE_TITLE', '')
    repo = os.environ.get('GITHUB_REPOSITORY', 'Zempi1/ZempiThemes')

    sections = parse_issue_sections(body)
    title_fallback = re.sub(r'^\[Тема\]\s*', '', issue_title, flags=re.IGNORECASE).strip()
    theme_name = find_section(sections, 'название темы')
    author = find_section(sections, 'ваш ник', 'ник автора') or issue_user
    description = find_section(sections, 'короткое описание', 'описание')

    pkg, uploaded_img_bytes, uploaded_img_ext, err = extract_submission_package(body)
    if pkg is None and uploaded_img_bytes is None:
        print(f'Skipping issue #{issue_num}: {err}')
        set_output_val('published', 'false')
        return 0

    if not theme_name:
        if pkg and clean_field(pkg.get('name')):
            theme_name = str(pkg['name']).strip()
        elif title_fallback:
            theme_name = title_fallback
        else:
            theme_name = f'Тема #{issue_num}'

    if pkg is None and uploaded_img_bytes is not None:
        pkg = build_package_from_image(theme_name, author, uploaded_img_bytes, uploaded_img_ext or '.jpg')
    else:
        pkg = sanitize_package(pkg or {}, theme_name, author)

    theme_id = f"{slugify(theme_name)}_{issue_num}"
    theme_dir = repo_root / 'themes' / theme_id
    theme_dir.mkdir(parents=True, exist_ok=True)

    # Extract/save preview image so themes NEVER lose their preview
    preview_bytes: bytes | None = None
    preview_ext = '.jpg'
    preview_url: str | None = None

    b64_preview = pkg.get('previewImageBase64')
    p_ext = (pkg.get('previewImageExtension') or '.jpg').lower()
    if b64_preview and p_ext in IMAGE_EXTS:
        try:
            preview_bytes = base64.b64decode(b64_preview)
            preview_ext = p_ext
        except Exception:
            preview_bytes = None

    if preview_bytes is None:
        b64_wall = pkg.get('customWallpaperBase64')
        w_ext = (pkg.get('customWallpaperExtension') or '.png').lower()
        if b64_wall and w_ext in IMAGE_EXTS:
            try:
                preview_bytes = base64.b64decode(b64_wall)
                preview_ext = w_ext
            except Exception:
                preview_bytes = None

    if preview_bytes is None and uploaded_img_bytes is not None:
        preview_bytes = uploaded_img_bytes
        preview_ext = uploaded_img_ext or '.jpg'

    if preview_bytes is None:
        for img_url in extract_image_urls(body):
            try:
                raw, ctype = download_url(img_url)
                if ctype.startswith('image/') or len(raw) > 256:
                    preview_bytes = raw
                    preview_ext = MIME_TO_EXT.get(ctype, '.jpg')
                    if preview_ext not in IMAGE_EXTS:
                        preview_ext = '.jpg'
                    break
            except Exception:
                continue

    if preview_bytes:
        preview_path = theme_dir / f'preview{preview_ext}'
        preview_path.write_bytes(preview_bytes)
        preview_url = f'https://raw.githubusercontent.com/{repo}/main/themes/{theme_id}/preview{preview_ext}'
        # Also ensure theme.zempi.json has previewImageBase64 & wallpaper fallback if customWallpaperBase64 was missing
        if not pkg.get('previewImageBase64'):
            pkg['previewImageExtension'] = preview_ext
            pkg['previewImageBase64'] = base64.b64encode(preview_bytes).decode('ascii')
        if pkg.get('backgroundPreset') == 'custom' and not pkg.get('customWallpaperBase64') and len(preview_bytes) <= MAX_EMBEDDED_BYTES:
            pkg['customWallpaperExtension'] = preview_ext
            pkg['customWallpaperBase64'] = base64.b64encode(preview_bytes).decode('ascii')

    if not description:
        description = build_auto_description(pkg, preview_bytes)

    preset_path = theme_dir / 'theme.zempi.json'
    preset_path.write_text(json.dumps(pkg, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    preset_url = f'https://raw.githubusercontent.com/{repo}/main/themes/{theme_id}/theme.zempi.json'

    entry = {
        'id': theme_id,
        'name': theme_name,
        'author': author,
        'description': description,
        'themeId': pkg.get('themeId', 'obsidian_bw'),
        'backgroundPreset': pkg.get('backgroundPreset', 'none'),
        'backgroundFitMode': 'Fill',
        'fontFamilyName': pkg.get('fontFamilyName', 'Segoe UI'),
        'glassOpacity': pkg.get('glassOpacity', 0.80),
        'backgroundDim': pkg.get('backgroundDim', 0.42),
        'pureTransparentMode': bool(pkg.get('pureTransparentMode', False)),
        'autoMatchTheme': pkg.get('autoMatchTheme', False),
        'syncThemeWithWindows': pkg.get('syncThemeWithWindows', False),
        'soundMode': pkg.get('soundMode', 'All'),
        'soundVolume': pkg.get('soundVolume', 0.65),
        'enablePhotoLiveEffect': bool(pkg.get('enablePhotoLiveEffect', False)),
        'pauseAnimationInTray': pkg.get('pauseAnimationInTray', True),
        'autoPauseLiveInGame': pkg.get('autoPauseLiveInGame', True),
        'animationQuality': pkg.get('animationQuality', '1080p'),
        'animationFps': pkg.get('animationFps', 30),
        'presetUrl': preset_url,
    }
    if preview_url:
        entry['previewImageUrl'] = preview_url

    themes = [t for t in catalog.get('themes', []) if t.get('id') != theme_id]
    themes.append(entry)
    catalog['catalogVersion'] = max(2, int(catalog.get('catalogVersion', 2)))
    catalog['updatedAt'] = datetime.date.today().isoformat()
    catalog['themes'] = themes
    catalog_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    regenerate_readme(catalog, repo_root)

    set_output_val('published', 'true')
    set_output_val('theme_id', theme_id)
    set_output_val('theme_name', theme_name)
    print(f'Published {theme_id} into themes/{theme_id}/ and themes-catalog.json')
    return 0


def set_output_val(key: str, value: str) -> None:
    out_file = os.environ.get('GITHUB_OUTPUT')
    if out_file:
        with open(out_file, 'a', encoding='utf-8') as f:
            f.write(f'{key}={value}\n')


if __name__ == '__main__':
    raise SystemExit(main())
