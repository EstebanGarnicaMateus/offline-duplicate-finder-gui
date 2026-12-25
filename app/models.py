"""Modelos ligeros en RAM (sin campos de hashes ni metadatos EXIF/GPS)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class FileRecord:
    """Representa un archivo escaneado sin almacenar hashes ni miniaturas."""

    path: str
    size: int
    mtime: float
    ext: str
    media_type: str  # "image", "video", "other"
    width: int = 0
    height: int = 0
    duration: float = 0.0
    quality_score: float = 0.0
    suggested_keep: bool = False
    keep: bool = False
    quarantined: bool = False


@dataclass(slots=True)
class DuplicateGroup:
    """Grupo de archivos duplicados exactos o visualmente similares."""

    group_id: int
    match_type: str  # "exact", "image_similar", "video_similar", "mixed_image", "mixed_video"
    files: list[FileRecord] = field(default_factory=list)

    def match_label(self) -> str:
        """Etiqueta legible en espanol del tipo de coincidencia."""
        labels = {
            "exact": "Duplicado exacto",
            "image_similar": "Imágenes similares (distinta calidad)",
            "video_similar": "Videos similares (distinta calidad)",
            "mixed_image": "Exacto + distinta calidad",
            "mixed_video": "Exacto + distinta calidad",
        }
        return labels.get(self.match_type, "Duplicado")


@dataclass(slots=True)
class ScanProgress:
    """Estado de progreso enviado desde el hilo trabajador hacia la GUI."""

    stage: str
    detail: str
    processed: int = 0
    total: int = 0
    speed_text: str = ""
    fraction: float = -1.0  # 0.0..1.0 o -1.0 para indeterminado


@dataclass(slots=True)
class QuarantineSummary:
    """Resumen de una operacion de cuarentena o simulacion."""

    dry_run: bool
    moved_count: int = 0
    total_bytes: int = 0
    per_drive_counts: dict[str, int] = field(default_factory=dict)
    sample_moves: list[tuple[str, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
