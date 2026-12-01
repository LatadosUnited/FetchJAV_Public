"""Thumbnail/portrait fetching and CTkImage/avatar rendering helpers."""

import io
import threading
from tkinter import font as tkfont
from typing import Optional
from urllib.parse import urlsplit

import customtkinter as ctk
import requests
try:
    from curl_cffi import requests as cffi_requests
    _use_cffi = True
except ImportError:
    _use_cffi = False
from PIL import Image, ImageDraw, ImageFont

import config
from config import headers
from locales import ui_font
from ssl_util import SharedSSLAdapter

# ── Thumbnail loader ────────────────────────────────────────────────
_thumb_session: Optional[requests.Session] = None
_thumb_lock = threading.Lock()
_thumb_cache: dict = {}   # url -> PIL.Image (raw, not CTkImage; Tk root needed)
_thumb_cache_lock = threading.Lock()   # guards _thumb_cache mutation across the 4 worker threads
_THUMB_SIZE = (1920, 1080)  # High resolution HD cache box for uncompromised sharpness on 1080p/4K screens


def _create_height_fitted_hd_ctk_image(
    img: Image.Image,
    target_w: int,
    target_h: int
) -> ctk.CTkImage:
    """
    Render thumbnail with HEIGHT as the primary fitting dimension.

    Rules:
    - Preserve original aspect ratio.
    - Never crop.
    - Never stretch/distort.
    - Never upscale a source image beyond its native resolution.
    - Prefer matching the target height.
    - If the image is narrower than the frame, leave black space on the sides.
    - If the image cannot fit at the requested height without exceeding the
      frame width, scale it down to fit the width instead.
    """

    target_w = max(1, int(target_w))
    target_h = max(1, int(target_h))

    if not img:
        empty = Image.new("RGB", (target_w, target_h), (16, 16, 22))
        return ctk.CTkImage(
            light_image=empty,
            dark_image=empty,
            size=(target_w, target_h)
        )

    img = img.convert("RGB")

    iw, ih = img.size

    if iw <= 0 or ih <= 0:
        empty = Image.new("RGB", (target_w, target_h), (16, 16, 22))
        return ctk.CTkImage(
            light_image=empty,
            dark_image=empty,
            size=(target_w, target_h)
        )

    # ------------------------------------------------------------
    # 1. PRIMARY RULE: fit by HEIGHT
    # ------------------------------------------------------------
    height_scale = target_h / ih

    # Never upscale a source image.
    height_scale = min(height_scale, 1.0)

    nw = max(1, int(round(iw * height_scale)))
    nh = max(1, int(round(ih * height_scale)))

    # ------------------------------------------------------------
    # 2. If height-fitting makes the image wider than the frame,
    #    reduce it to fit the WIDTH instead.
    #
    #    This prevents horizontal cropping.
    # ------------------------------------------------------------
    if nw > target_w:
        width_scale = target_w / iw

        # Never upscale.
        width_scale = min(width_scale, 1.0)

        nw = max(1, int(round(iw * width_scale)))
        nh = max(1, int(round(ih * width_scale)))

    # ------------------------------------------------------------
    # 3. High-quality resize
    # ------------------------------------------------------------
    if (nw, nh) != (iw, ih):
        resample_filter = getattr(
            Image,
            "Resampling",
            Image
        ).LANCZOS

        fitted = img.resize(
            (nw, nh),
            resample_filter
        )
    else:
        fitted = img.copy()

    # ------------------------------------------------------------
    # 4. Black thumbnail frame
    # ------------------------------------------------------------
    canvas_img = Image.new(
        "RGB",
        (target_w, target_h),
        (16, 16, 22)
    )

    # Center horizontally.
    px = max(0, (target_w - nw) // 2)

    # Center vertically.
    py = max(0, (target_h - nh) // 2)

    canvas_img.paste(
        fitted,
        (px, py)
    )

    return ctk.CTkImage(
        light_image=canvas_img,
        dark_image=canvas_img,
        size=(target_w, target_h)
    )


def _make_circular_avatar(img: Image.Image, diameter: int) -> ctk.CTkImage:
    """Centre-crop ``img`` to a square and mask it to a circle."""
    try:
        diameter = max(1, int(diameter))
        if not img:
            square = Image.new('RGB', (diameter, diameter), (16, 16, 22))
        else:
            img = img.convert('RGBA')
            iw, ih = img.size
            side = min(iw, ih)
            if side <= 0:
                side = diameter
            left = (iw - side) // 2
            top = (ih - side) // 2
            square = img.crop((left, top, left + side, top + side))
            if square.size != (diameter, diameter):
                resample_filter = getattr(Image, 'Resampling', Image).LANCZOS
                square = square.resize((diameter, diameter), resample_filter)
        mask = Image.new('L', (diameter, diameter), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, diameter, diameter), fill=255)
        square.putalpha(mask)
        return ctk.CTkImage(
            light_image=square,
            dark_image=square,
            size=(diameter, diameter)
        )
    except Exception:
        return _create_height_fitted_hd_ctk_image(img, diameter, diameter)


def _make_initials_avatar(text: str, diameter: int = 32, bg_color=None) -> ctk.CTkImage:
    """Generate a stylish circular avatar with initials."""
    diameter = max(16, int(diameter))
    img = Image.new('RGBA', (diameter, diameter), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if not bg_color:
        palette = [
            (255, 75, 110), (139, 92, 246), (59, 130, 246), (16, 185, 129),
            (245, 158, 11), (236, 72, 153), (99, 102, 241), (20, 184, 166)
        ]
        color_idx = sum(ord(c) for c in (text or 'A')) % len(palette)
        bg_color = palette[color_idx]

    draw.ellipse((0, 0, diameter - 1, diameter - 1), fill=bg_color)

    clean_txt = (text or '?').strip()
    words = clean_txt.split()
    if len(words) >= 2:
        initials = (words[0][0] + words[1][0]).upper()
    else:
        initials = clean_txt[:2].upper() if len(clean_txt) >= 2 else clean_txt[:1].upper()

    try:
        font = ImageFont.load_default()
    except Exception:
        font = None

    bbox = draw.textbbox((0, 0), initials, font=font) if font and hasattr(draw, 'textbbox') else (0, 0, 10, 10)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (diameter - tw) / 2
    ty = (diameter - th) / 2
    draw.text((tx, ty), initials, fill=(255, 255, 255, 255), font=font)

    return ctk.CTkImage(light_image=img, dark_image=img, size=(diameter, diameter))


def _get_thumb_session() -> requests.Session:
    global _thumb_session
    if _thumb_session is None:
        with _thumb_lock:
            if _thumb_session is None:
                s = requests.Session()
                s.mount('http://', requests.adapters.HTTPAdapter(pool_connections=8,
                                                                 pool_maxsize=32))
                s.mount('https://', SharedSSLAdapter(pool_connections=8,
                                                     pool_maxsize=32))
                _thumb_session = s
    return _thumb_session


def _thumbnail_request_context(url: str, site_key: str = ''):
    """Build thumbnail headers and a domain-scoped SupJav/Hanime clearance jar."""
    request_headers = dict(headers)
    cookies = None
    try:
        parsed = urlsplit(str(url or ''))
        host = (parsed.hostname or '').lower().rstrip('.')
    except (TypeError, ValueError):
        return request_headers, cookies

    if 'hanime.tv' in host or 'hanime-cdn' in host:
        request_headers['Referer'] = 'https://hanime.tv/'
        return request_headers, cookies

    if 'hanime1' in host:
        request_headers['Referer'] = 'https://hanime1.me/'
        return request_headers, cookies

    if 'tnaflix' in host:
        request_headers['Referer'] = 'https://www.tnaflix.com/'
        return request_headers, cookies

    trusted_supjav = (
        str(site_key or '').lower() == 'supjav'
        and parsed.scheme.lower() == 'https'
        and host in {'supjav.com', 'www.supjav.com', 'img.supjav.com'}
    )
    if not trusted_supjav:
        return request_headers, cookies

    request_headers['Referer'] = 'https://supjav.com/'
    override = config.get_cf_override('supjav.com') or {}
    if override.get('ua'):
        request_headers['User-Agent'] = override['ua']
    if override.get('cookie'):
        cookies = requests.cookies.RequestsCookieJar()
        cookies.set(
            'cf_clearance', override['cookie'], domain='.supjav.com',
            path='/', secure=True)
    return request_headers, cookies


def _fit_image(img: Image.Image, target_w: int, target_h: int) -> tuple[Image.Image, int, int]:
    """Scale img so the COMPLETE image fits inside target_w x target_h without cropping or zooming in beyond original size."""
    if not img or target_w <= 1 or target_h <= 1:
        return img, max(1, target_w), max(1, target_h)
    iw, ih = img.size
    if iw <= 0 or ih <= 0:
        return img, max(1, target_w), max(1, target_h)
    scale = min(1.0, target_w / iw, target_h / ih)
    nw = max(1, int(round(iw * scale)))
    nh = max(1, int(round(ih * scale)))
    if (nw, nh) != (iw, ih):
        img_scaled = img.resize((nw, nh), Image.LANCZOS)
    else:
        img_scaled = img
    return img_scaled, nw, nh


def _fetch_thumbnail(url: str, site_key: str = '') -> Optional[Image.Image]:
    """Download and decode a thumbnail; cached per-URL."""
    if not url:
        return None
    cached = _thumb_cache.get(url)
    if cached is not None:
        return cached
    request_headers, cookies = _thumbnail_request_context(url, site_key)
    attempts = [(request_headers, cookies)]
    if request_headers != headers or cookies is not None:
        # A saved browser context can expire. Match the listing fetcher's
        # behavior by trying one ordinary request before declaring failure.
        attempts.append((dict(headers), None))

    for attempt_headers, attempt_cookies in attempts:
        request_kwargs = {
            'headers': attempt_headers,
            'timeout': 12,
            **config.proxy_request_kwargs(),
        }
        if attempt_cookies is not None:
            request_kwargs['cookies'] = attempt_cookies
        response = None
        img = None
        try:
            response = _get_thumb_session().get(url, **request_kwargs)
            if response.status_code == 200:
                img = Image.open(io.BytesIO(response.content)).convert('RGB')
                img.thumbnail(_THUMB_SIZE, Image.LANCZOS)
        except Exception:
            pass
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass

        # Fallback to curl_cffi if standard request failed
        if img is None and _use_cffi:
            try:
                cffi_headers = {k: v for k, v in attempt_headers.items() if str(k).lower() != 'user-agent'}
                cffi_resp = cffi_requests.get(
                    url,
                    headers=cffi_headers,
                    cookies=attempt_cookies,
                    timeout=12,
                    impersonate='chrome',
                    **config.proxy_request_kwargs()
                )
                if cffi_resp.status_code == 200:
                    img = Image.open(io.BytesIO(cffi_resp.content)).convert('RGB')
                    img.thumbnail(_THUMB_SIZE, Image.LANCZOS)
            except Exception:
                pass

        if img is not None:
            with _thumb_cache_lock:
                _thumb_cache[url] = img
                if len(_thumb_cache) > 200:
                    for k in list(_thumb_cache.keys())[:40]:
                        _thumb_cache.pop(k, None)
            return img
    return None


def _fit_card_button_font(text, max_width, base_size=10, bold=False):
    """Return the largest font tuple (family, size[, 'bold']) whose text fits
    inside max_width px, so inline card buttons never clip when the window is
    resized small. Falls back to the smallest readable size (8)."""
    family = ui_font()
    weights = ('bold',) if bold else ()
    avail = max(10, (max_width or 0) - 6)
    for size in (base_size, base_size - 1, base_size - 2, 8):
        try:
            if tkfont.Font(family=family, size=size).measure(text) <= avail:
                return (family, size) + weights
        except Exception:
            continue
    return (family, 8) + weights


def _fetch_actress_portrait(url: str) -> Optional[Image.Image]:
    """Download an actress portrait from a Cloudflare-protected CDN (e.g.
    cdn.javmiku.com) using the browser-impersonating scraper; cached per-URL."""
    if not url:
        return None
    cached = _thumb_cache.get(url)
    if cached is not None:
        return cached
    img = None
    try:
        from metadata_fetcher import _make_cloud_scraper
        with _make_cloud_scraper() as scraper:
            response = scraper.get(
                url, timeout=15,
                headers={
                    'Referer': 'https://jav.guru/',
                    'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                },
                **config.proxy_request_kwargs())
            if response is not None and getattr(response, 'status_code', 0) == 200:
                img = Image.open(io.BytesIO(response.content)).convert('RGB')
                img.thumbnail(_THUMB_SIZE, Image.LANCZOS)
            try:
                response.close()
            except Exception:
                pass
    except Exception:
        img = None
    if img is None:
        img = _fetch_thumbnail(url, '')
    if img is not None:
        with _thumb_cache_lock:
            _thumb_cache[url] = img
    return img
