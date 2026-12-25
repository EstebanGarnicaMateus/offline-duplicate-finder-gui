"""Etapa 1: Deteccion de duplicados exactos en RAM (tamano -> 64KB/64KB -> completo)."""

from __future__ import annotations

import hashlib
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from app.config import MAX_IO_WORKERS, PARTIAL_READ_BYTES, STREAM_CHUNK_BYTES
from app.models import FileRecord, ScanProgress

ProgressCallback = Callable[[ScanProgress], None]
_IO_BATCH_SIZE = 256


def _hash_head_tail(path: str, size: int) -> bytes | None:
    """Lee primeros 64 KB y ultimos 64 KB (o todo si <= 128 KB) en RAM."""
    hasher = hashlib.blake2b(digest_size=16)
    try:
        with open(path, "rb") as fh:
            if size <= 2 * PARTIAL_READ_BYTES:
                while True:
                    chunk = fh.read(PARTIAL_READ_BYTES)
                    if not chunk:
                        break
                    hasher.update(chunk)
            else:
                head = fh.read(PARTIAL_READ_BYTES)
                hasher.update(head)
                fh.seek(size - PARTIAL_READ_BYTES)
                tail = fh.read(PARTIAL_READ_BYTES)
                hasher.update(tail)
        return hasher.digest()
    except (OSError, PermissionError):
        return None


def _hash_full(path: str, cancel_event: threading.Event) -> bytes | None:
    """Calcula firma completa por bloques de 1 MB sin cargar todo el archivo en RAM."""
    hasher = hashlib.blake2b(digest_size=16)
    try:
        with open(path, "rb") as fh:
            while True:
                if cancel_event.is_set():
                    return None
                chunk = fh.read(STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                hasher.update(chunk)
        return hasher.digest()
    except (OSError, PermissionError):
        return None


def find_exact_duplicates(
    files: list[FileRecord],
    cancel_event: threading.Event,
    progress_cb: ProgressCallback | None = None,
) -> list[list[int]]:
    """Devuelve grupos de indices de archivos identicos byte por byte."""
    if not files or cancel_event.is_set():
        return []

    # Paso 1A: Agrupar por tamano exacto en bytes.
    by_size: dict[int, list[int]] = defaultdict(list)
    for idx, rec in enumerate(files):
        by_size[rec.size].append(idx)

    size_candidates: list[int] = []
    for indices in by_size.values():
        if len(indices) >= 2:
            size_candidates.extend(indices)
    by_size.clear()

    if not size_candidates or cancel_event.is_set():
        return []

    # Paso 1B: Comparar primeros 64 KB + ultimos 64 KB.
    by_partial: dict[tuple[int, bytes], list[int]] = defaultdict(list)
    total_partial = len(size_candidates)
    processed_partial = 0
    start_time = time.monotonic()
    last_report = 0.0

    with ThreadPoolExecutor(max_workers=MAX_IO_WORKERS) as executor:
        for batch_start in range(0, total_partial, _IO_BATCH_SIZE):
            if cancel_event.is_set():
                return []
            batch = size_candidates[batch_start : batch_start + _IO_BATCH_SIZE]
            futures = {
                executor.submit(_hash_head_tail, files[i].path, files[i].size): i
                for i in batch
            }
            for fut in as_completed(futures):
                if cancel_event.is_set():
                    for pending in futures:
                        pending.cancel()
                    return []
                idx = futures[fut]
                digest = fut.result()
                processed_partial += 1
                if digest is not None:
                    by_partial[(files[idx].size, digest)].append(idx)

                now = time.monotonic()
                if progress_cb and (
                    (now - last_report) >= 0.2 or processed_partial == total_partial
                ):
                    last_report = now
                    elapsed = max(now - start_time, 0.001)
                    rate = processed_partial / elapsed
                    progress_cb(
                        ScanProgress(
                            stage="Etapa 1/3: Duplicados exactos (64 KB)",
                            detail=f"Comparando cabecera y cola: {processed_partial:,} / {total_partial:,}",
                            processed=processed_partial,
                            total=total_partial,
                            speed_text=f"{rate:,.0f} archivos/s",
                            fraction=processed_partial / total_partial,
                        )
                    )

    size_candidates.clear()

    exact_groups: list[list[int]] = []
    full_candidates: list[int] = []
    small_limit = 2 * PARTIAL_READ_BYTES
    for (fsize, _digest), indices in by_partial.items():
        if len(indices) < 2:
            continue
        if fsize <= small_limit:
            # Ya se leyo por completo en el paso parcial.
            exact_groups.append(indices)
        else:
            full_candidates.extend(indices)
    by_partial.clear()

    if not full_candidates or cancel_event.is_set():
        return exact_groups

    # Paso 1C: Comparar archivo completo por bloques de 1 MB.
    by_full: dict[tuple[int, bytes], list[int]] = defaultdict(list)
    total_full = len(full_candidates)
    total_bytes = sum(files[i].size for i in full_candidates)
    processed_full = 0
    processed_bytes = 0
    start_time = time.monotonic()
    last_report = 0.0

    with ThreadPoolExecutor(max_workers=MAX_IO_WORKERS) as executor:
        for batch_start in range(0, total_full, _IO_BATCH_SIZE):
            if cancel_event.is_set():
                return []
            batch = full_candidates[batch_start : batch_start + _IO_BATCH_SIZE]
            futures = {
                executor.submit(_hash_full, files[i].path, cancel_event): i
                for i in batch
            }
            for fut in as_completed(futures):
                if cancel_event.is_set():
                    for pending in futures:
                        pending.cancel()
                    return []
                idx = futures[fut]
                digest = fut.result()
                processed_full += 1
                processed_bytes += files[idx].size
                if digest is not None:
                    by_full[(files[idx].size, digest)].append(idx)

                now = time.monotonic()
                if progress_cb and (
                    (now - last_report) >= 0.2 or processed_full == total_full
                ):
                    last_report = now
                    elapsed = max(now - start_time, 0.001)
                    mb_s = (processed_bytes / (1024 * 1024)) / elapsed
                    progress_cb(
                        ScanProgress(
                            stage="Etapa 1/3: Duplicados exactos (completo)",
                            detail=f"Verificando bloques: {processed_full:,} / {total_full:,}",
                            processed=processed_full,
                            total=total_full,
                            speed_text=f"{mb_s:,.1f} MB/s",
                            fraction=(processed_bytes / total_bytes)
                            if total_bytes > 0
                            else (processed_full / total_full),
                        )
                    )

    for indices in by_full.values():
        if len(indices) >= 2:
            exact_groups.append(indices)
    by_full.clear()
    full_candidates.clear()

    return exact_groups
