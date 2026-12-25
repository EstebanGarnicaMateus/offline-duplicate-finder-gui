"""Calculo de puntaje tecnico sugerido y formateo de tamanos/duracion."""

from __future__ import annotations

from app.models import DuplicateGroup


def format_size(num_bytes: int) -> str:
    """Convierte bytes a texto legible (KB, MB, GB, TB)."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    value = float(num_bytes)
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024.0 or unit == "TB":
            return f"{value:.2f} {unit}"
    return f"{value:.2f} TB"


def format_duration(seconds: float) -> str:
    """Convierte segundos a formato MM:SS o HH:MM:SS."""
    if seconds <= 0:
        return "—"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def score_and_suggest_group(group: DuplicateGroup) -> None:
    """Calcula calidad tecnica y marca automaticamente el mejor archivo sugerido.

    Nunca borra ni mueve archivos; solo establece la sugerencia inicial.
    """
    files = group.files
    if not files:
        return

    is_video_group = group.match_type in ("video_similar", "mixed_video") or all(
        f.media_type == "video" for f in files
    )
    is_image_group = (not is_video_group) and (
        group.match_type in ("image_similar", "mixed_image")
        or all(f.media_type == "image" for f in files)
    )

    if is_video_group:
        pixels_list = [f.width * f.height for f in files]
        bitrates = [
            (f.size * 8.0 / f.duration) if f.duration > 0 else float(f.size)
            for f in files
        ]
        max_pixels = max(pixels_list) if pixels_list else 0
        max_bitrate = max(bitrates) if bitrates else 0.0
        for rec, px, br in zip(files, pixels_list, bitrates):
            px_norm = (px / max_pixels) if max_pixels > 0 else 0.0
            br_norm = (br / max_bitrate) if max_bitrate > 0 else 0.0
            rec.quality_score = (0.65 * px_norm) + (0.35 * br_norm)
    elif is_image_group:
        pixels_list = [f.width * f.height for f in files]
        max_pixels = max(pixels_list) if pixels_list else 0
        max_size = max(f.size for f in files)
        for rec, px in zip(files, pixels_list):
            px_norm = (px / max_pixels) if max_pixels > 0 else 0.0
            sz_norm = (rec.size / max_size) if max_size > 0 else 0.0
            rec.quality_score = (0.65 * px_norm) + (0.35 * sz_norm)
    else:
        max_size = max(f.size for f in files)
        min_mtime = min(f.mtime for f in files)
        max_mtime = max(f.mtime for f in files)
        span = max_mtime - min_mtime
        for rec in files:
            sz_norm = (rec.size / max_size) if max_size > 0 else 0.0
            mt_norm = ((rec.mtime - min_mtime) / span) if span > 0 else 1.0
            rec.quality_score = (0.70 * sz_norm) + (0.30 * mt_norm)

    # Ordenar mejor calidad primero (a la izquierda en la vista de revision).
    files.sort(key=lambda r: (round(r.quality_score, 6), r.size, -len(r.path)), reverse=True)
    for pos, rec in enumerate(files):
        rec.suggested_keep = pos == 0
        rec.keep = pos == 0
