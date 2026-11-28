import base64
import datetime
import io
import json
import os
import re
import urllib.request
import zipfile
import zlib
from pathlib import Path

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


def slugify(text: str) -> str:
    s = ''.join(TRANSLIT.get(ch, ch) for ch in text.lower())
    s = re.sub(r'[^a-z0-9]+', '_', s).strip('_')
    return s[:40] or 'custom_theme'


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


def download_url(url: str) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={'User-Agent': 'ZempiThemes-Publisher/1.0'})
    with urllib.request.urlopen(req, timeout=20) as resp:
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
    return {re.sub(r'^(.)', lambda m: m.group(1).lower(), k): v for k, v in obj.items()}


def normalize_pkg_keys(obj: dict) -> dict:
    out = {}
    for k, v in obj.items():
        lk = k[0].lower() + k[1:] if k else k
        out[lk] = v
    return out


def extract_submission_package(body: str) -> tuple[dict | None, str | None]:
    # 1. Try file attachments (.json / .zempi.json / .zip)
    file_urls = re.findall(r'https://github\.com/user-attachments/files/[^\s)\]">]+', body)
    for url in file_urls:
        try:
            raw, _ = download_url(url)
            if url.lower().endswith('.zip'):
                with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                    for name in zf.namelist():
                        if name.lower().endswith(('.json', '.zempi', '.zempi-theme')):
                            return normalize_pkg_keys(json.loads(zf.read(name).decode('utf-8-sig'))), None
            else:
                return normalize_pkg_keys(json.loads(raw.decode('utf-8-sig'))), None
        except Exception:
            continue

    # 2. Try embedded raw JSON block in body
    json_match = re.search(r'\{[\s\S]*?"[Tt]hemeId"[\s\S]*?\}', body)
    if json_match:
        try:
            return normalize_pkg_keys(json.loads(json_match.group(0))), None
        except Exception:
            pass

    # 3. Try share code ZEMPI1:...
    pkg = decode_share_code(body)
    if pkg:
        return pkg, None

    return None, 'Could not find valid ZEMPI1: code or .zempi.json attachment.'


def extract_preview_url(body: str) -> str | None:
    patterns = [
        r'!\[[^\]]*\]\((https://[^\s)]+)\)',
        r'<img[^>]+src=["\'](https://[^"\']+)["\']',
        r'(https://github\.com/user-attachments/assets/[^\s)\]">]+)'
    ]
    for pat in patterns:
        m = re.search(pat, body, re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def set_output(key: str, value: str) -> None:
    out_file = os.environ.get('GITHUB_OUTPUT')
    if out_file:
        with open(out_file, 'a', encoding='utf-8') as f:
            f.write(f'{key}={value}\n')


def main() -> int:
    body = os.environ.get('ISSUE_BODY', '')
    issue_num = os.environ.get('ISSUE_NUMBER', '0')
    issue_user = os.environ.get('ISSUE_USER', 'Zempi')
    repo = os.environ.get('GITHUB_REPOSITORY', 'Zempi1/ZempiThemes')

    sections = parse_issue_sections(body)
    theme_name = sections.get('название темы') or f'Тема #{issue_num}'
    author = sections.get('ваш ник') or sections.get('ник автора') or issue_user
    description = sections.get('короткое описание') or 'Пользовательская тема оформления Zempi'

    pkg, err = extract_submission_package(body)
    if not pkg:
        print(f'Skipping issue #{issue_num}: {err}')
        set_output('published', 'false')
        return 0

    theme_id = f"{slugify(theme_name)}_{issue_num}"
    Path('presets').mkdir(exist_ok=True)
    Path('previews').mkdir(exist_ok=True)

    # Save preview image from explicit previewImageBase64, embedded image base64, or attached screenshot
    preview_url = None
    b64_preview = pkg.get('previewImageBase64')
    preview_ext = (pkg.get('previewImageExtension') or '.jpg').lower()
    if b64_preview and preview_ext in ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp'):
        try:
            img_bytes = base64.b64decode(b64_preview)
            preview_path = Path('previews') / f'{theme_id}{preview_ext}'
            preview_path.write_bytes(img_bytes)
            preview_url = f'https://raw.githubusercontent.com/{repo}/main/previews/{theme_id}{preview_ext}'
        except Exception:
            preview_url = None

    if not preview_url:
        b64_img = pkg.get('customWallpaperBase64')
        ext = (pkg.get('customWallpaperExtension') or '.png').lower()
        if b64_img and ext in ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp'):
            try:
                img_bytes = base64.b64decode(b64_img)
                preview_path = Path('previews') / f'{theme_id}{ext}'
                preview_path.write_bytes(img_bytes)
                preview_url = f'https://raw.githubusercontent.com/{repo}/main/previews/{theme_id}{ext}'
            except Exception:
                preview_url = None

    if not preview_url:
        attached_img_url = extract_preview_url(body)
        if attached_img_url:
            try:
                img_bytes, ctype = download_url(attached_img_url)
                if ctype.startswith('image/'):
                    img_ext = MIME_TO_EXT.get(ctype, '.png')
                    preview_path = Path('previews') / f'{theme_id}{img_ext}'
                    preview_path.write_bytes(img_bytes)
                    preview_url = f'https://raw.githubusercontent.com/{repo}/main/previews/{theme_id}{img_ext}'
            except Exception:
                preview_url = None

    # Save full preset file (including any customWallpaperBase64 if attached)
    preset_file_obj = dict(pkg)
    preset_file_obj['name'] = theme_name
    preset_file_obj['author'] = author
    preset_path = Path('presets') / f'Zempi_{theme_id}.zempi.json'
    preset_path.write_text(json.dumps(preset_file_obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    preset_url = f'https://raw.githubusercontent.com/{repo}/main/presets/Zempi_{theme_id}.zempi.json'

    catalog_path = Path('themes-catalog.json')
    if catalog_path.exists():
        catalog = json.loads(catalog_path.read_text(encoding='utf-8-sig'))
    else:
        catalog = {'catalogVersion': 2, 'updatedAt': '', 'themes': []}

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

    set_output('published', 'true')
    set_output('theme_id', theme_id)
    set_output('theme_name', theme_name)
    print(f'Published {theme_id} into themes-catalog.json')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
