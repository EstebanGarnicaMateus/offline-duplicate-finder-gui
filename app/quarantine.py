"""Movimiento seguro a _CUARENTENA_DUPLICADOS por unidad y modo simulacion."""

from __future__ import annotations

import os
import shutil

from app.config import QUARANTINE_DIR_NAME
from app.models import FileRecord, QuarantineSummary

_MAX_SAMPLE_MOVES = 20


def build_quarantine_destination(
    source_path: str,
    reserved: set[str] | None = None,
) -> tuple[str, str]:
    """Calcula la ruta destino en _CUARENTENA_DUPLICADOS de la unidad de origen.

    Devuelve (clave_unidad, ruta_destino_sin_colision).
    """
    abs_src = os.path.abspath(source_path)
    drive, tail = os.path.splitdrive(abs_src)
    tail = tail.lstrip("\\/")

    if drive:
        drive_key = drive.upper()
        quarantine_root = os.path.join(drive + os.sep, QUARANTINE_DIR_NAME)
    else:
        drive_key = "RAIZ"
        quarantine_root = os.path.join(os.path.dirname(abs_src), QUARANTINE_DIR_NAME)

    candidate = os.path.join(quarantine_root, tail) if tail else os.path.join(
        quarantine_root, os.path.basename(abs_src)
    )

    stem, ext = os.path.splitext(candidate)
    counter = 1
    while os.path.exists(candidate) or (
        reserved is not None and os.path.normcase(candidate) in reserved
    ):
        candidate = f"{stem}_{counter}{ext}"
        counter += 1

    if reserved is not None:
        reserved.add(os.path.normcase(candidate))
    return drive_key, candidate


def execute_quarantine(
    records: list[FileRecord],
    dry_run: bool = True,
) -> QuarantineSummary:
    """Simula o ejecuta el movimiento a cuarentena (nunca borrado permanente)."""
    summary = QuarantineSummary(dry_run=dry_run)
    reserved: set[str] = set()

    for rec in records:
        if rec.keep or rec.quarantined:
            continue

        drive_key, dst_path = build_quarantine_destination(rec.path, reserved)

        if dry_run:
            summary.moved_count += 1
            summary.total_bytes += rec.size
            summary.per_drive_counts[drive_key] = (
                summary.per_drive_counts.get(drive_key, 0) + 1
            )
            if len(summary.sample_moves) < _MAX_SAMPLE_MOVES:
                summary.sample_moves.append((rec.path, dst_path))
            continue

        try:
            if not os.path.exists(rec.path):
                summary.errors.append(f"No encontrado: {rec.path}")
                continue
            parent_dir = os.path.dirname(dst_path)
            os.makedirs(parent_dir, exist_ok=True)
            shutil.move(rec.path, dst_path)
            rec.quarantined = True
            summary.moved_count += 1
            summary.total_bytes += rec.size
            summary.per_drive_counts[drive_key] = (
                summary.per_drive_counts.get(drive_key, 0) + 1
            )
            if len(summary.sample_moves) < _MAX_SAMPLE_MOVES:
                summary.sample_moves.append((rec.path, dst_path))
        except (OSError, PermissionError) as exc:
            summary.errors.append(f"{rec.path} -> {exc}")

    return summary
