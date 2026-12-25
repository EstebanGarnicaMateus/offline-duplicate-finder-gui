"""Orquestador de las 3 etapas de deteccion en RAM."""

from __future__ import annotations

import gc
import threading
from collections import defaultdict
from typing import Callable

from app.exact_matcher import find_exact_duplicates
from app.media_hasher import find_similar_images, find_similar_videos
from app.models import DuplicateGroup, ScanProgress
from app.scanner import collect_files
from app.scorer import score_and_suggest_group

ProgressCallback = Callable[[ScanProgress], None]


class _IndexUnionFind:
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


def run_scan_pipeline(
    roots: list[str],
    enable_exact: bool,
    enable_images: bool,
    enable_videos: bool,
    cancel_event: threading.Event,
    progress_cb: ProgressCallback | None = None,
) -> list[DuplicateGroup]:
    """Ejecuta escaneo + Etapa 1 (exactos) + Etapa 2 (imagenes) + Etapa 3 (videos)."""
    files = collect_files(roots, cancel_event, progress_cb)
    if cancel_event.is_set() or not files:
        return []

    exact_groups_idx: list[list[int]] = []
    if enable_exact:
        exact_groups_idx = find_exact_duplicates(files, cancel_event, progress_cb)
        if cancel_event.is_set():
            return []

    # Mapear que indices pertenecen a un grupo exacto para evitar hashear
    # copias identicas multiples veces en Etapas 2 y 3.
    in_exact: set[int] = set()
    exact_image_groups: list[list[int]] = []
    exact_video_groups: list[list[int]] = []
    rep_image_map: dict[int, list[int]] = {}
    rep_video_map: dict[int, list[int]] = {}

    for grp in exact_groups_idx:
        in_exact.update(grp)
        rep = grp[0]
        mtype = files[rep].media_type
        if mtype == "image":
            exact_image_groups.append(grp)
            rep_image_map[rep] = grp
        elif mtype == "video":
            exact_video_groups.append(grp)
            rep_video_map[rep] = grp

    # Podar en memoria los registros singleton no multimedia que ya no se necesitan.
    keep_old_indices: list[int] = []
    for idx, rec in enumerate(files):
        if idx in in_exact:
            keep_old_indices.append(idx)
        elif enable_images and rec.media_type == "image":
            keep_old_indices.append(idx)
        elif enable_videos and rec.media_type == "video":
            keep_old_indices.append(idx)

    if len(keep_old_indices) < len(files):
        old_to_new = {old: new for new, old in enumerate(keep_old_indices)}
        files = [files[old] for old in keep_old_indices]
        exact_groups_idx = [[old_to_new[i] for i in grp] for grp in exact_groups_idx]
        in_exact = {old_to_new[i] for i in in_exact}
        exact_image_groups = [[old_to_new[i] for i in grp] for grp in exact_image_groups]
        exact_video_groups = [[old_to_new[i] for i in grp] for grp in exact_video_groups]
        rep_image_map = {
            old_to_new[rep]: [old_to_new[i] for i in grp]
            for rep, grp in rep_image_map.items()
        }
        rep_video_map = {
            old_to_new[rep]: [old_to_new[i] for i in grp]
            for rep, grp in rep_video_map.items()
        }
        old_to_new.clear()
        gc.collect()

    similar_image_groups: list[list[int]] = []
    if enable_images and not cancel_event.is_set():
        img_candidates: list[tuple[int, str]] = []
        for idx, rec in enumerate(files):
            if rec.media_type != "image":
                continue
            if idx not in in_exact or idx in rep_image_map:
                img_candidates.append((idx, rec.path))
        similar_image_groups = find_similar_images(
            img_candidates, files, cancel_event, progress_cb
        )
        img_candidates.clear()
        # Propagar resolucion del representante a sus duplicados exactos.
        for rep, grp in rep_image_map.items():
            w, h = files[rep].width, files[rep].height
            if w > 0 and h > 0:
                for member in grp[1:]:
                    files[member].width = w
                    files[member].height = h
        gc.collect()
        if cancel_event.is_set():
            return []

    similar_video_groups: list[list[int]] = []
    if enable_videos and not cancel_event.is_set():
        vid_candidates: list[tuple[int, str]] = []
        for idx, rec in enumerate(files):
            if rec.media_type != "video":
                continue
            if idx not in in_exact or idx in rep_video_map:
                vid_candidates.append((idx, rec.path))
        similar_video_groups = find_similar_videos(
            vid_candidates, files, cancel_event, progress_cb
        )
        vid_candidates.clear()
        # Propagar resolucion y duracion del representante a sus duplicados exactos.
        for rep, grp in rep_video_map.items():
            w, h, dur = files[rep].width, files[rep].height, files[rep].duration
            if w > 0 or h > 0 or dur > 0:
                for member in grp[1:]:
                    files[member].width = w
                    files[member].height = h
                    files[member].duration = dur
        gc.collect()
        if cancel_event.is_set():
            return []

    # Unificar grupos superpuestos (exacto + similar) mediante Union-Find.
    uf = _IndexUnionFind(len(files))
    exact_flag = [False] * len(files)
    img_sim_flag = [False] * len(files)
    vid_sim_flag = [False] * len(files)

    for grp in exact_groups_idx:
        first = grp[0]
        exact_flag[first] = True
        for other in grp[1:]:
            exact_flag[other] = True
            uf.union(first, other)

    for grp in similar_image_groups:
        first = grp[0]
        img_sim_flag[first] = True
        for other in grp[1:]:
            img_sim_flag[other] = True
            uf.union(first, other)

    for grp in similar_video_groups:
        first = grp[0]
        vid_sim_flag[first] = True
        for other in grp[1:]:
            vid_sim_flag[other] = True
            uf.union(first, other)

    merged: dict[int, list[int]] = defaultdict(list)
    for idx in range(len(files)):
        if exact_flag[idx] or img_sim_flag[idx] or vid_sim_flag[idx]:
            merged[uf.find(idx)].append(idx)

    groups: list[DuplicateGroup] = []
    for indices in merged.values():
        if len(indices) < 2:
            continue
        has_exact = any(exact_flag[i] for i in indices)
        has_img_sim = any(img_sim_flag[i] for i in indices)
        has_vid_sim = any(vid_sim_flag[i] for i in indices)

        if has_exact and has_img_sim:
            match_type = "mixed_image"
        elif has_exact and has_vid_sim:
            match_type = "mixed_video"
        elif has_img_sim:
            match_type = "image_similar"
        elif has_vid_sim:
            match_type = "video_similar"
        else:
            match_type = "exact"

        group = DuplicateGroup(
            group_id=0,
            match_type=match_type,
            files=[files[i] for i in indices],
        )
        score_and_suggest_group(group)
        groups.append(group)

    # Ordenar primero los grupos que liberarian mayor espacio en disco.
    groups.sort(
        key=lambda g: sum(r.size for r in g.files[1:]),
        reverse=True,
    )
    for pos, group in enumerate(groups, start=1):
        group.group_id = pos

    merged.clear()
    exact_groups_idx.clear()
    similar_image_groups.clear()
    similar_video_groups.clear()
    gc.collect()

    return groups
