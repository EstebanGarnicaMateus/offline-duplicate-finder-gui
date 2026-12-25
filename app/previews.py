"""Generacion de vistas previas exclusivamente en RAM (nunca guarda miniaturas)."""

from __future__ import annotations

import os

os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")

import cv2
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:
    if hasattr(cv2, "utils") and hasattr(cv2.utils, "logging"):
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except Exception:
    pass

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

from app.config import PREVIEW_SIZE
from app.models import FileRecord

_BG_COLOR = (30, 34, 42)
_BORDER_COLOR = (68, 76, 92)


def _get_font(size: int) -> ImageFont.ImageFont:
    for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _fit_on_canvas(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    canvas = Image.new("RGB", size, _BG_COLOR)
    contained = ImageOps.contain(img, (size[0] - 8, size[1] - 8))
    x = (size[0] - contained.width) // 2
    y = (size[1] - contained.height) // 2
    canvas.paste(contained, (x, y))
    return canvas


def _draw_play_badge(canvas: Image.Image) -> None:
    draw = ImageDraw.Draw(canvas, "RGBA")
    w, h = canvas.size
    r = 16
    cx, cy = w - 26, h - 24
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(15, 18, 24, 200), outline=(255, 255, 255, 180), width=1)
    tri = [(cx - 5, cy - 8), (cx - 5, cy + 8), (cx + 8, cy)]
    draw.polygon(tri, fill=(255, 255, 255, 235))


def _accent_for_ext(ext: str) -> tuple[int, int, int]:
    ext = ext.lower()
    if ext == ".pdf":
        return (196, 69, 69)
    if ext in (".doc", ".docx", ".txt", ".rtf", ".odt"):
        return (66, 129, 201)
    if ext in (".xls", ".xlsx", ".csv", ".ods"):
        return (56, 152, 96)
    if ext in (".zip", ".rar", ".7z", ".tar", ".gz"):
        return (184, 134, 52)
    if ext in (".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg"):
        return (138, 92, 186)
    return (96, 108, 128)


def _draw_file_badge(ext: str, size: tuple[int, int], subtitle: str = "") -> Image.Image:
    canvas = Image.new("RGB", size, _BG_COLOR)
    draw = ImageDraw.Draw(canvas)
    w, h = size
    accent = _accent_for_ext(ext)

    # Icono minimalista de documento centrado.
    card_w, card_h = 84, 98
    x0 = (w - card_w) // 2
    y0 = (h - card_h) // 2 - (8 if subtitle else 0)
    x1, y1 = x0 + card_w, y0 + card_h
    draw.rounded_rectangle((x0, y0, x1, y1), radius=10, fill=(42, 48, 59), outline=_BORDER_COLOR, width=2)
    draw.rounded_rectangle((x0 + 10, y0 + 54, x1 - 10, y0 + 82), radius=5, fill=accent)

    label = (ext.lstrip(".").upper() or "FILE")[:6]
    font_big = _get_font(15)
    bbox = draw.textbbox((0, 0), label, font=font_big)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text((x0 + (card_w - tw) / 2, y0 + 58 + (20 - th) / 2), label, fill=(255, 255, 255), font=font_big)

    # Lineas decorativas superiores del icono.
    for dy, lw in ((18, 44), (29, 54), (40, 36)):
        draw.line((x0 + 15, y0 + dy, x0 + 15 + lw, y0 + dy), fill=(112, 122, 140), width=3)

    if subtitle:
        font_sm = _get_font(11)
        sb = draw.textbbox((0, 0), subtitle, font=font_sm)
        sw = sb[2] - sb[0]
        draw.text(((w - sw) / 2, h - 24), subtitle, fill=(176, 184, 198), font=font_sm)

    return canvas


def load_preview_pil(
    record: FileRecord,
    size: tuple[int, int] = PREVIEW_SIZE,
) -> Image.Image:
    """Genera la vista previa en RAM sin leer EXIF ni escribir archivos en disco."""
    if record.media_type == "image":
        try:
            with Image.open(record.path) as img:
                if record.width <= 0 or record.height <= 0:
                    record.width, record.height = img.size
                rgb = img.convert("RGB")
                return _fit_on_canvas(rgb, size)
        except Exception:
            return _draw_file_badge(record.ext, size, "Sin vista previa")

    if record.media_type == "video":
        cap = None
        try:
            cap = cv2.VideoCapture(record.path)
            if cap.isOpened():
                if record.width <= 0 or record.height <= 0:
                    record.width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
                    record.height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
                if record.duration <= 0:
                    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
                    fc = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                    if fps > 0 and fc > 0:
                        record.duration = fc / fps
                ret, frame = cap.read()
                if ret and frame is not None:
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    pil_img = Image.fromarray(rgb)
                    canvas = _fit_on_canvas(pil_img, size)
                    _draw_play_badge(canvas)
                    return canvas
        except Exception:
            pass
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
        return _draw_file_badge(record.ext, size, "Sin vista previa")

    return _draw_file_badge(record.ext, size)
