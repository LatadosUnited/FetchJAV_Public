# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the desktop app's Python core (one folder, no window).
# Build with:  npm run build:core   (from desktop/)
# Output:      desktop/sidecar/dist/fetchjav-core/fetchjav-core.exe
# Based on build_tmp/JableTV_Modern.spec, without the Tk UI, subtitles,
# OCR and tray packages the core does not load.
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

HERE = Path(SPECPATH)
REPO = HERE.parent.parent

datas = []
binaries = []
hiddenimports = [
    'cloudscraper', 'Crypto.Cipher.AES', 'm3u8', 'bs4', 'requests', 'certifi',
    'imageio_ffmpeg', 'imageio_ffmpeg.binaries',
    'curl_cffi', '_cffi_backend', 'socks', 'urllib3.contrib.socks',
    'ssl_util', 'downloads_api', 'preview_api', 'settings_api', 'update_api', 'updater', 'subtitles_api',
    'subtitle_engine', 'subtitle_domain', 'remote_asr', 'llm_translation',
    'translation_settings', 'opencc',
]

# Package data: cloudscraper browser profiles, certifi certs, curl_cffi's
# libcurl-impersonate, the ffmpeg binary used for the final MP4 remux and
# for subtitle audio, OpenCC's dictionaries (Traditional Chinese) and yt-dlp's
# site extractors (Pornhub and pasted links from other sites).
for pkg in ('cloudscraper', 'certifi', 'curl_cffi', 'imageio_ffmpeg', 'opencc', 'yt_dlp'):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

# Site adapters read helper scripts that live next to them (HanimeTV).
datas += [(str(REPO / 'M3U8Sites'), 'M3U8Sites')]
datas += [(str(REPO / 'LICENSE'), '.'), (str(REPO / 'THIRD_PARTY_NOTICES.md'), '.')]

a = Analysis(
    [str(HERE / 'fetchjav_api.py')],
    pathex=[str(REPO), str(HERE)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # The core never loads these; keep them out even if an import mentions them.
    excludes=[
        'tkinter', 'customtkinter', 'PIL', 'pystray', 'vlc',
        'ctranslate2', 'sentencepiece', 'numpy', 'opencc',
        'torch', 'torchvision', 'matplotlib', 'scipy', 'easyocr',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='fetchjav-core',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    # A console program so stdin/stdout work; Tauri starts it with no window.
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(REPO / 'logo.ico'),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='fetchjav-core',
)
