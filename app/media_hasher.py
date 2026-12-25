"""Etapas 2 y 3: Firmas perceptuales en RAM para imagenes y videos.

Nota: Este modulo NO debe importar tkinter ni customtkinter porque se importa
desde subprocesos de ProcessPoolExecutor en Windows.
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import Callable

# Reducir mensajes ruidosos de OpenCV antes de importarlo.
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")

import cv2
import imagehash
from PIL import Image

try:
    if hasattr(cv2, "utils") and hasattr(cv2.utils, "logging"):
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except Exception:
    pass

# Soporte opcional para .heic sin obligar a instalar la libreria.
try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

from app.config import (
    IMAGE_ASPECT_RATIO_MIN,
    IMAGE_DHASH_THRESHOLD,
    IMAGE_VDHASH_THRESHOLD,
    MAX_CPU_WORKERS,
    MEDIA_BATCH_SIZE,
    VIDEO_ASPECT_RATIO_MIN,
    VIDEO_AVG_DHASH_THRESHOLD,
    VIDEO_FRAME_DHASH_THRESHOLD,
    VIDEO_FRAME_POSITIONS,
)
from app.models import FileRecord, ScanProgress

ProgressCallback = Callable[[ScanProgress], None]

# 6 bandas que cubren los 64 bits (11+11+11+11+10+10 = 64).
# Por principio del palomar, cualquier par con distancia de Hamming <= 5
# coincide exactamente en al menos una banda (100% de recall).
_MIH_BANDS: tuple[tuple[int, int], ...] = (
    (0, 0x7FF),
    (11, 0x7FF),
    (22, 0x7FF),
    (33, 0x7FF),
    (44, 0x3FF),
    (54, 0x3FF),
)


class _DisjointSet:
    """Estructura Union-Find ligera para agrupar coincidencias."""

    __slots__ = ("parent",)

    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        parent = self.parent
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra = self.find(a)
        rb = self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _bool_array_to_int(arr) -> int:
    """Convierte una matriz booleana 8x8 en un entero de 64 bits."""
    value = 0
    for bit in arr.flat:
        value = (value << 1) | int(bool(bit))
    return value


def _aspect_compatible(w1: int, h1: int, w2: int, h2: int, min_ratio: float) -> bool:
    if w1 <= 0 or h1 <= 0 or w2 <= 0 or h2 <= 0:
        return True
    r1 = w1 / h1
    r2 = w2 / h2
    ratio = min(r1, r2) / max(r1, r2)
    return ratio >= min_ratio


def compute_image_signature(
    item: tuple[int, str],
) -> tuple[int, int, int, int, int, bool] | None:
    """Calcula dHash horizontal y vertical de 64 bits en escala de grises (solo RAM).

    Nunca lee metadatos EXIF/GPS/camara.
    """
    idx, path = item
    try:
        with Image.open(path) as img:
            width, height = img.size
            if img.format == "JPEG":
                try:
                    img.draft("L", (64, 64))
                except Exception:
                    pass
            gray = img.convert("L")
            h_hash = _bool_array_to_int(imagehash.dhash(gray, hash_size=8).hash)
            v_hash = _bool_array_to_int(imagehash.dhash_vertical(gray, hash_size=8).hash)
            tiny = gray.resize((9, 8))
            lo, hi = tiny.getextrema()
            is_non_flat = (hi - lo) >= 5
            return (idx, int(width), int(height), h_hash, v_hash, is_non_flat)
    except Exception:
        return None


def compute_video_signature(
    item: tuple[int, str],
) -> tuple[int, int, int, float, int, int, int, int] | None:
    """Extrae 3 fotogramas clave (15%, 50%, 85%) en RAM y calcula sus dHash de 64 bits."""
    idx, path = item
    cap = None
    try:
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return None

        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration = (frame_count / fps) if (fps > 0.0 and frame_count > 0) else 0.0

        if frame_count < 3 or duration <= 0.5:
            return (idx, width, height, duration, 0, 0, 0, 0)

        hashes = [0, 0, 0]
        valid_mask = 0
        for k, pct in enumerate(VIDEO_FRAME_POSITIONS):
            target = max(0, min(frame_count - 1, int(frame_count * pct)))
            cap.set(cv2.CAP_PROP_POS_FRAMES, target)
            ret, frame = cap.read()
            if not ret or frame is None:
                continue
            if width <= 0 or height <= 0:
                height, width = frame.shape[:2]
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
            diff = resized[:, 1:] > resized[:, :-1]
            hashes[k] = _bool_array_to_int(diff)
            if (int(resized.max()) - int(resized.min())) >= 5:
                valid_mask |= 1 << k

        return (idx, width, height, duration, hashes[0], hashes[1], hashes[2], valid_mask)
    except Exception:
        return None
    finally:
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass


def find_similar_images(
    candidates: list[tuple[int, str]],
    files: list[FileRecord],
    cancel_event: threading.Event,
    progress_cb: ProgressCallback | None = None,
) -> list[list[int]]:
    """Agrupa imagenes visualmente similares usando firmas dHash en RAM."""
    total = len(candidates)
    if total == 0 or cancel_event.is_set():
        return []

    # (idx, width, height, h_hash, v_hash)
    valid_sigs: list[tuple[int, int, int, int, int]] = []
    processed = 0
    start_time = time.monotonic()
    last_report = 0.0

    executor = ProcessPoolExecutor(max_workers=MAX_CPU_WORKERS)
    try:
        for batch_start in range(0, total, MEDIA_BATCH_SIZE):
            if cancel_event.is_set():
                executor.shutdown(wait=False, cancel_futures=True)
                return []
            batch = candidates[batch_start : batch_start + MEDIA_BATCH_SIZE]
            futures = [executor.submit(compute_image_signature, item) for item in batch]
            for fut in as_completed(futures):
                if cancel_event.is_set():
                    for pending in futures:
                        pending.cancel()
                    executor.shutdown(wait=False, cancel_futures=True)
                    return []
                processed += 1
                try:
                    res = fut.result()
                except Exception:
                    res = None
                if res is not None:
                    idx, w, h, h_hash, v_hash, is_non_flat = res
                    files[idx].width = w
                    files[idx].height = h
                    if is_non_flat:
                        valid_sigs.append((idx, w, h, h_hash, v_hash))

                now = time.monotonic()
                if progress_cb and ((now - last_report) >= 0.2 or processed == total):
                    last_report = now
                    elapsed = max(now - start_time, 0.001)
                    rate = processed / elapsed
                    progress_cb(
                        ScanProgress(
                            stage="Etapa 2/3: Imágenes de distinta calidad",
                            detail=f"Calculando firmas en RAM: {processed:,} / {total:,}",
                            processed=processed,
                            total=total,
                            speed_text=f"{rate:,.1f} img/s",
                            fraction=processed / total,
                        )
                    )
    finally:
        executor.shutdown(wait=True, cancel_futures=cancel_event.is_set())

    if len(valid_sigs) < 2 or cancel_event.is_set():
        valid_sigs.clear()
        return []

    if progress_cb:
        progress_cb(
            ScanProgress(
                stage="Etapa 2/3: Imágenes de distinta calidad",
                detail=f"Agrupando {len(valid_sigs):,} firmas visuales en RAM...",
                processed=total,
                total=total,
                speed_text="",
                fraction=1.0,
            )
        )

    # Colapsar primero firmas exactamente iguales (h_hash, v_hash) para acelerar MIH.
    exact_sig_buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    unique_reps: list[tuple[int, int, int, int, int]] = []  # (rep_pos, w, h, h_hash, v_hash)
    rep_members: list[list[int]] = []

    for idx, w, h, h_hash, v_hash in valid_sigs:
        key = (h_hash, v_hash)
        bucket = exact_sig_buckets.get(key)
        if bucket is None:
            rep_pos = len(rep_members)
            exact_sig_buckets[key] = [rep_pos]
            rep_members.append([idx])
            unique_reps.append((rep_pos, w, h, h_hash, v_hash))
        else:
            rep_members[bucket[0]].append(idx)

    exact_sig_buckets.clear()
    valid_sigs.clear()

    n_reps = len(unique_reps)
    dsu = _DisjointSet(n_reps)

    # Indice multi-banda sobre h_hash.
    buckets: list[dict[int, list[int]]] = [defaultdict(list) for _ in _MIH_BANDS]
    for rep_pos, _w, _h, h_hash, _v_hash in unique_reps:
        for b_idx, (shift, mask) in enumerate(_MIH_BANDS):
            buckets[b_idx][(h_hash >> shift) & mask].append(rep_pos)

    for b_dict in buckets:
        if cancel_event.is_set():
            return []
        for members in b_dict.values():
            m_len = len(members)
            if m_len < 2 or m_len > 256:
                continue
            for a_i in range(m_len):
                ra = members[a_i]
                _, wa, ha, h1, v1 = unique_reps[ra]
                for b_i in range(a_i + 1, m_len):
                    rb = members[b_i]
                    if dsu.find(ra) == dsu.find(rb):
                        continue
                    _, wb, hb, h2, v2 = unique_reps[rb]
                    if (h1 ^ h2).bit_count() > IMAGE_DHASH_THRESHOLD:
                        continue
                    if (v1 ^ v2).bit_count() > IMAGE_VDHASH_THRESHOLD:
                        continue
                    if not _aspect_compatible(wa, ha, wb, hb, IMAGE_ASPECT_RATIO_MIN):
                        continue
                    dsu.union(ra, rb)

    buckets.clear()

    grouped: dict[int, list[int]] = defaultdict(list)
    for rep_pos in range(n_reps):
        root = dsu.find(rep_pos)
        grouped[root].extend(rep_members[rep_pos])

    groups = [indices for indices in grouped.values() if len(indices) >= 2]
    grouped.clear()
    rep_members.clear()
    unique_reps.clear()
    return groups


def find_similar_videos(
    candidates: list[tuple[int, str]],
    files: list[FileRecord],
    cancel_event: threading.Event,
    progress_cb: ProgressCallback | None = None,
) -> list[list[int]]:
    """Agrupa videos visualmente similares comparando 3 fotogramas clave en RAM."""
    total = len(candidates)
    if total == 0 or cancel_event.is_set():
        return []

    # (duration, idx, width, height, h15, h50, h85, valid_mask)
    valid_sigs: list[tuple[float, int, int, int, int, int, int, int]] = []
    processed = 0
    start_time = time.monotonic()
    last_report = 0.0

    executor = ProcessPoolExecutor(max_workers=MAX_CPU_WORKERS)
    try:
        for batch_start in range(0, total, MEDIA_BATCH_SIZE):
            if cancel_event.is_set():
                executor.shutdown(wait=False, cancel_futures=True)
                return []
            batch = candidates[batch_start : batch_start + MEDIA_BATCH_SIZE]
            futures = [executor.submit(compute_video_signature, item) for item in batch]
            for fut in as_completed(futures):
                if cancel_event.is_set():
                    for pending in futures:
                        pending.cancel()
                    executor.shutdown(wait=False, cancel_futures=True)
                    return []
                processed += 1
                try:
                    res = fut.result()
                except Exception:
                    res = None
                if res is not None:
                    idx, w, h, dur, h15, h50, h85, mask = res
                    files[idx].width = w
                    files[idx].height = h
                    files[idx].duration = dur
                    if mask.bit_count() >= 2:
                        valid_sigs.append((dur, idx, w, h, h15, h50, h85, mask))

                now = time.monotonic()
                if progress_cb and ((now - last_report) >= 0.2 or processed == total):
                    last_report = now
                    elapsed = max(now - start_time, 0.001)
                    rate = processed / elapsed
                    progress_cb(
                        ScanProgress(
                            stage="Etapa 3/3: Videos de distinta calidad",
                            detail=f"Analizando 3 fotogramas clave: {processed:,} / {total:,}",
                            processed=processed,
                            total=total,
                            speed_text=f"{rate:,.1f} vid/s",
                            fraction=processed / total,
                        )
                    )
    finally:
        executor.shutdown(wait=True, cancel_futures=cancel_event.is_set())

    n_sigs = len(valid_sigs)
    if n_sigs < 2 or cancel_event.is_set():
        valid_sigs.clear()
        return []

    if progress_cb:
        progress_cb(
            ScanProgress(
                stage="Etapa 3/3: Videos de distinta calidad",
                detail=f"Comparando {n_sigs:,} firmas de video en RAM...",
                processed=total,
                total=total,
                speed_text="",
                fraction=1.0,
            )
        )

    # Ordenar por duracion para ventana deslizante O(n * k).
    valid_sigs.sort(key=lambda item: item[0])
    dsu = _DisjointSet(n_sigs)

    for i in range(n_sigs):
        if cancel_event.is_set():
            return []
        dur_i, _idx_i, w_i, h_i, h15_i, h50_i, h85_i, mask_i = valid_sigs[i]
        hashes_i = (h15_i, h50_i, h85_i)
        for j in range(i + 1, n_sigs):
            dur_j, _idx_j, w_j, h_j, h15_j, h50_j, h85_j, mask_j = valid_sigs[j]
            max_diff = max(2.5, 0.05 * dur_j)
            if (dur_j - dur_i) > max_diff:
                break
            if dsu.find(i) == dsu.find(j):
                continue
            common_mask = mask_i & mask_j
            if common_mask.bit_count() < 2:
                continue
            if not _aspect_compatible(w_i, h_i, w_j, h_j, VIDEO_ASPECT_RATIO_MIN):
                continue

            hashes_j = (h15_j, h50_j, h85_j)
            dists: list[int] = []
            for k in range(3):
                if common_mask & (1 << k):
                    dists.append((hashes_i[k] ^ hashes_j[k]).bit_count())
            close_count = sum(1 for d in dists if d <= VIDEO_FRAME_DHASH_THRESHOLD)
            avg_dist = sum(dists) / len(dists)
            if close_count >= 2 and avg_dist <= VIDEO_AVG_DHASH_THRESHOLD:
                dsu.union(i, j)

    grouped: dict[int, list[int]] = defaultdict(list)
    for pos in range(n_sigs):
        grouped[dsu.find(pos)].append(valid_sigs[pos][1])

    groups = [indices for indices in grouped.values() if len(indices) >= 2]
    grouped.clear()
    valid_sigs.clear()
    return groups
