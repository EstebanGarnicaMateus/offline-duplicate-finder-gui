"""Constantes de configuracion del Buscador de Duplicados Offline."""

from __future__ import annotations

import os

APP_TITLE = "Buscador de Duplicados Offline"
QUARANTINE_DIR_NAME = "_CUARENTENA_DUPLICADOS"

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".heic", ".bmp"})
VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".mkv", ".avi", ".webm"})

EXCLUDED_DIR_NAMES = frozenset(
    {
        "windows",
        "program files",
        "program files (x86)",
        "programdata",
        "appdata",
        "$recycle.bin",
        "system volume information",
        "_cuarentena_duplicados",
    }
)

# Lectura por bloques para duplicados exactos (Etapa 1).
PARTIAL_READ_BYTES = 65536  # 64 KB
STREAM_CHUNK_BYTES = 1048576  # 1 MB

# Umbrales perceptuales para imagenes (Etapa 2).
IMAGE_DHASH_THRESHOLD = 5
IMAGE_VDHASH_THRESHOLD = 6
IMAGE_ASPECT_RATIO_MIN = 0.85

# Umbrales perceptuales para videos con 3 fotogramas clave (Etapa 3).
VIDEO_FRAME_POSITIONS = (0.15, 0.50, 0.85)
VIDEO_FRAME_DHASH_THRESHOLD = 8
VIDEO_AVG_DHASH_THRESHOLD = 8.0
VIDEO_ASPECT_RATIO_MIN = 0.80

# Miniaturas generadas solo en RAM.
PREVIEW_SIZE = (220, 150)

# Limites de concurrencia y lotes para cuidar HDDs externos y RAM (16 GB).
MAX_IO_WORKERS = 4
MAX_CPU_WORKERS = min(max(1, (os.cpu_count() or 2) - 1), 8)
MEDIA_BATCH_SIZE = 128
