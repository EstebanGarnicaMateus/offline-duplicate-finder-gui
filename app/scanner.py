"""Escaneo rapido de unidades y carpetas locales con exclusiones de sistema."""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from typing import Callable

from app.config import EXCLUDED_DIR_NAMES, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from app.models import FileRecord, ScanProgress

ProgressCallback = Callable[[ScanProgress], None]


def get_windows_drives() -> list[str]:
    """Devuelve las raices de unidades montadas sin listar archivos personales."""
    if os.name == "nt":
        drives: list[str] = []
        try:
            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            for idx in range(26):
                if bitmask & (1 << idx):
                    drives.append(f"{chr(65 + idx)}:\\")
            return drives
        except Exception:
            pass
        # Respaldo en Windows si GetLogicalDrives fallara.
        for code in range(65, 91):
            root = f"{chr(code)}:\\"
            if os.path.exists(root):
                drives.append(root)
        return drives
    return ["/"]


def normalize_and_prune_roots(paths: list[str]) -> list[str]:
    """Normaliza rutas absolutas y elimina duplicados o subcarpetas redundantes."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in paths:
        if not raw or not raw.strip():
            continue
        abs_path = os.path.normpath(os.path.abspath(raw.strip()))
        # Mantener barra final en raices de unidad Windows (ej. "D:\\").
        drive, tail = os.path.splitdrive(abs_path)
        if drive and (not tail or tail in ("\\", "/")):
            abs_path = drive + os.sep
        key = os.path.normcase(abs_path)
        if key not in seen:
            seen.add(key)
            cleaned.append(abs_path)

    # Ordenar de rutas mas cortas a mas largas para podar subcarpetas cubiertas.
    cleaned.sort(key=lambda p: len(os.path.normcase(p)))
    pruned: list[str] = []
    pruned_norm: list[str] = []
    for path in cleaned:
        norm = os.path.normcase(path)
        covered = False
        for parent in pruned_norm:
            if norm == parent:
                covered = True
                break
            parent_prefix = parent if parent.endswith(os.sep) else parent + os.sep
            if norm.startswith(parent_prefix):
                covered = True
                break
        if not covered:
            pruned.append(path)
            pruned_norm.append(norm)
    return pruned


def _classify_extension(ext: str) -> str:
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in VIDEO_EXTENSIONS:
        return "video"
    return "other"


def _is_excluded_dir(name: str) -> bool:
    return name.lower() in EXCLUDED_DIR_NAMES


def collect_files(
    roots: list[str],
    cancel_event: threading.Event,
    progress_cb: ProgressCallback | None = None,
) -> list[FileRecord]:
    """Recorre carpetas con os.scandir() iterativo sin seguir enlaces simbolicos."""
    normalized_roots = normalize_and_prune_roots(roots)
    records: list[FileRecord] = []
    seen_paths: set[str] = set()
    stack: list[str] = list(reversed(normalized_roots))

    start_time = time.monotonic()
    last_report = 0.0

    # Si el usuario selecciono explicitamente una carpeta cuyo nombre coincide con
    # una exclusion, igual se respeta la exclusion para sus subcarpetas.
    while stack:
        if cancel_event.is_set():
            break

        current_dir = stack.pop()
        try:
            with os.scandir(current_dir) as entries:
                for entry in entries:
                    if cancel_event.is_set():
                        break
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if _is_excluded_dir(entry.name):
                                continue
                            stack.append(entry.path)
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        st = entry.stat(follow_symlinks=False)
                        if st.st_size <= 0:
                            continue
                    except (OSError, PermissionError):
                        continue

                    norm_key = os.path.normcase(entry.path)
                    if norm_key in seen_paths:
                        continue
                    seen_paths.add(norm_key)

                    _, raw_ext = os.path.splitext(entry.name)
                    ext = sys.intern(raw_ext.lower())
                    media_type = _classify_extension(ext)
                    records.append(
                        FileRecord(
                            path=entry.path,
                            size=st.st_size,
                            mtime=st.st_mtime,
                            ext=ext,
                            media_type=media_type,
                        )
                    )

                    now = time.monotonic()
                    if progress_cb and (now - last_report) >= 0.2:
                        last_report = now
                        elapsed = max(now - start_time, 0.001)
                        rate = len(records) / elapsed
                        progress_cb(
                            ScanProgress(
                                stage="Escaneando carpetas",
                                detail=f"{len(records):,} archivos indexados en RAM",
                                processed=len(records),
                                total=0,
                                speed_text=f"{rate:,.0f} archivos/s",
                                fraction=-1.0,
                            )
                        )
        except (OSError, PermissionError):
            continue

    seen_paths.clear()

    if progress_cb and not cancel_event.is_set():
        elapsed = max(time.monotonic() - start_time, 0.001)
        rate = len(records) / elapsed
        progress_cb(
            ScanProgress(
                stage="Escaneando carpetas",
                detail=f"Indexacion completada: {len(records):,} archivos",
                processed=len(records),
                total=len(records),
                speed_text=f"{rate:,.0f} archivos/s",
                fraction=1.0 if records else 0.0,
            )
        )

    return records
