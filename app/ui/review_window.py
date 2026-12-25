"""Ventana de revision comparativa de duplicados (vistas previas solo en RAM)."""

from __future__ import annotations

from tkinter import messagebox

import customtkinter as ctk

from app.config import APP_TITLE, PREVIEW_SIZE, QUARANTINE_DIR_NAME
from app.models import DuplicateGroup, FileRecord, QuarantineSummary
from app.previews import load_preview_pil
from app.quarantine import execute_quarantine
from app.scorer import format_duration, format_size


class ReviewWindow(ctk.CTkToplevel):
    """Muestra cada grupo de duplicados con tarjetas comparables y cuarentena segura."""

    def __init__(
        self,
        master: ctk.CTk,
        groups: list[DuplicateGroup],
        dry_run_var: ctk.BooleanVar,
    ) -> None:
        super().__init__(master)
        self.title(f"Revisión de duplicados — {APP_TITLE}")
        self.geometry("1040x690")
        self.minsize(780, 540)

        self._groups = groups
        self._dry_run_var = dry_run_var
        self._current_index = 0
        self._active_images: list[ctk.CTkImage] = []
        self._card_vars: list[tuple[FileRecord, ctk.BooleanVar]] = []

        self._build_ui()
        self._update_mode_banner()
        self._render_current_group()

        self.bind("<Left>", lambda _e: self._prev_group())
        self.bind("<Right>", lambda _e: self._next_group())
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(50, self._focus_window)

    def _focus_window(self) -> None:
        self.lift()
        self.focus()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Barra superior de navegacion.
        nav = ctk.CTkFrame(self)
        nav.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 6))
        nav.grid_columnconfigure(1, weight=1)

        self._btn_prev = ctk.CTkButton(
            nav, text="◀ Anterior", width=110, height=32, command=self._prev_group
        )
        self._btn_prev.grid(row=0, column=0, padx=10, pady=10)

        center = ctk.CTkFrame(nav, fg_color="transparent")
        center.grid(row=0, column=1, sticky="ew", padx=8)

        self._lbl_group_title = ctk.CTkLabel(
            center,
            text="",
            font=ctk.CTkFont(size=16, weight="bold"),
        )
        self._lbl_group_title.pack(anchor="center")

        self._lbl_match_type = ctk.CTkLabel(
            center,
            text="",
            font=ctk.CTkFont(size=12),
            text_color=("gray35", "gray70"),
        )
        self._lbl_match_type.pack(anchor="center")

        self._btn_next = ctk.CTkButton(
            nav, text="Siguiente ▶", width=110, height=32, command=self._next_group
        )
        self._btn_next.grid(row=0, column=2, padx=10, pady=10)

        # Banner de modo Simulacion / Real.
        self._banner = ctk.CTkFrame(self)
        self._banner.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 6))
        self._banner.grid_columnconfigure(0, weight=1)

        self._lbl_banner = ctk.CTkLabel(
            self._banner,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            anchor="w",
        )
        self._lbl_banner.grid(row=0, column=0, sticky="ew", padx=12, pady=7)

        self._sw_dry_run = ctk.CTkSwitch(
            self._banner,
            text="Modo Simulación",
            variable=self._dry_run_var,
            progress_color="#2e7d32",
            command=self._update_mode_banner,
        )
        self._sw_dry_run.grid(row=0, column=1, padx=12, pady=7)

        # Area central de tarjetas comparables.
        self._cards_frame = ctk.CTkScrollableFrame(self, orientation="horizontal")
        self._cards_frame.grid(row=2, column=0, sticky="nsew", padx=16, pady=4)

        # Advertencia si el usuario desmarca todos los archivos del grupo actual.
        self._lbl_warning = ctk.CTkLabel(
            self,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#e65100",
        )
        self._lbl_warning.grid(row=3, column=0, sticky="w", padx=20, pady=(2, 0))

        # Barra inferior de acciones.
        footer = ctk.CTkFrame(self)
        footer.grid(row=4, column=0, sticky="ew", padx=16, pady=(6, 14))
        footer.grid_columnconfigure(0, weight=1)

        self._lbl_summary = ctk.CTkLabel(
            footer,
            text="",
            font=ctk.CTkFont(size=13, weight="bold"),
            anchor="w",
        )
        self._lbl_summary.grid(row=0, column=0, sticky="w", padx=12, pady=10)

        self._btn_apply_group = ctk.CTkButton(
            footer,
            text="Aplicar a este grupo",
            width=165,
            height=34,
            fg_color=("gray65", "gray32"),
            hover_color=("gray55", "gray42"),
            command=self._apply_current_group,
        )
        self._btn_apply_group.grid(row=0, column=1, padx=(8, 8), pady=10)

        self._btn_apply_all = ctk.CTkButton(
            footer,
            text="Aplicar a todos los grupos",
            width=195,
            height=34,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._apply_all_groups,
        )
        self._btn_apply_all.grid(row=0, column=2, padx=(0, 12), pady=10)

    def _update_mode_banner(self) -> None:
        if self._dry_run_var.get():
            self._banner.configure(fg_color=("#e8f5e9", "#1b3320"))
            self._lbl_banner.configure(
                text="MODO SIMULACIÓN (SOLO LECTURA) — Ningún archivo será movido ni modificado",
                text_color=("#1b5e20", "#a5d6a7"),
            )
            self._btn_apply_group.configure(text="Simular este grupo")
            self._btn_apply_all.configure(text="Simular todos los grupos")
        else:
            self._banner.configure(fg_color=("#fff3e0", "#3b2611"))
            self._lbl_banner.configure(
                text=(
                    f"MODO REAL — Los archivos no conservados se moverán a {QUARANTINE_DIR_NAME} "
                    "en su unidad (nunca borrado permanente)"
                ),
                text_color=("#e65100", "#ffcc80"),
            )
            self._btn_apply_group.configure(text="Cuarentena: este grupo")
            self._btn_apply_all.configure(text="Cuarentena: todos los grupos")

    def _clear_cards(self) -> None:
        for child in self._cards_frame.winfo_children():
            child.destroy()
        self._active_images.clear()
        self._card_vars.clear()

    def _render_current_group(self) -> None:
        self._clear_cards()
        if not self._groups:
            return

        group = self._groups[self._current_index]
        total = len(self._groups)
        count = len(group.files)

        self._lbl_group_title.configure(
            text=f"Grupo {self._current_index + 1} de {total} — {count} archivos encontrados"
        )
        self._lbl_match_type.configure(text=group.match_label())

        self._btn_prev.configure(state="normal" if self._current_index > 0 else "disabled")
        self._btn_next.configure(
            state="normal" if self._current_index < (total - 1) else "disabled"
        )

        for col, rec in enumerate(group.files):
            self._create_file_card(col, rec)

        self._update_status_labels()

    def _create_file_card(self, col: int, rec: FileRecord) -> None:
        card_width = 270
        border_color = "#2e7d32" if rec.suggested_keep else ("gray72", "gray32")
        border_width = 2 if rec.suggested_keep else 1

        card = ctk.CTkFrame(
            self._cards_frame,
            width=card_width,
            border_color=border_color,
            border_width=border_width,
        )
        card.grid(row=0, column=col, sticky="n", padx=8, pady=8)
        card.grid_propagate(True)

        # Insignia superior.
        if rec.quarantined:
            badge_text = "EN CUARENTENA"
            badge_bg = ("gray60", "gray30")
            badge_fg = ("white", "gray90")
        elif rec.suggested_keep:
            badge_text = "★ CONSERVAR (SUGERIDO)"
            badge_bg = "#2e7d32"
            badge_fg = "white"
        else:
            badge_text = "Copia candidata"
            badge_bg = ("gray82", "gray25")
            badge_fg = ("gray20", "gray85")

        badge = ctk.CTkLabel(
            card,
            text=badge_text,
            fg_color=badge_bg,
            text_color=badge_fg,
            corner_radius=6,
            font=ctk.CTkFont(size=11, weight="bold"),
            height=24,
        )
        badge.pack(fill="x", padx=10, pady=(10, 8))

        # Vista previa generada en RAM.
        pil_img = load_preview_pil(rec, PREVIEW_SIZE)
        ctk_img = ctk.CTkImage(
            light_image=pil_img, dark_image=pil_img, size=PREVIEW_SIZE
        )
        self._active_images.append(ctk_img)

        preview_lbl = ctk.CTkLabel(card, text="", image=ctk_img)
        preview_lbl.pack(padx=14, pady=(0, 8))

        # Datos tecnicos minimos (SIN hashes ni EXIF/GPS/camara).
        info_lines = [f"Tamaño: {format_size(rec.size)}"]
        if rec.media_type in ("image", "video") and rec.width > 0 and rec.height > 0:
            info_lines.append(f"Resolución: {rec.width} × {rec.height}")
        if rec.media_type == "video" and rec.duration > 0:
            info_lines.append(f"Duración: {format_duration(rec.duration)}")

        ctk.CTkLabel(
            card,
            text="\n".join(info_lines),
            font=ctk.CTkFont(size=12, weight="bold"),
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 6))

        # Ruta completa exacta (solo lectura).
        ctk.CTkLabel(
            card,
            text="Ruta:",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=("gray35", "gray70"),
            anchor="w",
        ).pack(fill="x", padx=12)

        path_box = ctk.CTkTextbox(card, width=card_width - 24, height=74, wrap="char")
        path_box.insert("1.0", rec.path)
        path_box.configure(state="disabled", font=ctk.CTkFont(size=11))
        path_box.pack(fill="x", padx=12, pady=(2, 8))

        # Casilla Conservar / Enviar a cuarentena.
        var_keep = ctk.BooleanVar(value=rec.keep)
        self._card_vars.append((rec, var_keep))

        def on_toggle(record: FileRecord = rec, var: ctk.BooleanVar = var_keep) -> None:
            record.keep = bool(var.get())
            chk.configure(
                text="Conservar este archivo"
                if record.keep
                else "Enviar a cuarentena"
            )
            self._update_status_labels()

        chk = ctk.CTkCheckBox(
            card,
            text=(
                "Ya en cuarentena"
                if rec.quarantined
                else ("Conservar este archivo" if rec.keep else "Enviar a cuarentena")
            ),
            variable=var_keep,
            command=on_toggle,
            state="disabled" if rec.quarantined else "normal",
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        chk.pack(anchor="w", padx=12, pady=(2, 12))

    def _update_status_labels(self) -> None:
        all_pending = [
            rec
            for grp in self._groups
            for rec in grp.files
            if not rec.keep and not rec.quarantined
        ]
        total_bytes = sum(r.size for r in all_pending)
        self._lbl_summary.configure(
            text=(
                f"Para cuarentena (todos los grupos): "
                f"{len(all_pending):,} archivos ({format_size(total_bytes)})"
            )
        )

        # Advertir si el usuario desmarco todos los archivos activos del grupo actual.
        group = self._groups[self._current_index]
        active = [r for r in group.files if not r.quarantined]
        if active and not any(r.keep for r in active):
            self._lbl_warning.configure(
                text="Aviso: Ningún archivo está marcado para conservar en este grupo."
            )
        else:
            self._lbl_warning.configure(text="")

    def _prev_group(self) -> None:
        if self._current_index > 0:
            self._current_index -= 1
            self._render_current_group()

    def _next_group(self) -> None:
        if self._current_index < len(self._groups) - 1:
            self._current_index += 1
            self._render_current_group()

    def _run_action(self, records: list[FileRecord], scope_label: str) -> None:
        pending = [r for r in records if not r.keep and not r.quarantined]
        if not pending:
            messagebox.showinfo(
                APP_TITLE, f"No hay archivos marcados para cuarentena en {scope_label}."
            )
            return

        dry_run = bool(self._dry_run_var.get())
        total_bytes = sum(r.size for r in pending)

        if not dry_run:
            confirmed = messagebox.askyesno(
                APP_TITLE,
                (
                    f"Se moverán {len(pending):,} archivos ({format_size(total_bytes)}) "
                    f"a la carpeta {QUARANTINE_DIR_NAME} de su respectiva unidad.\n\n"
                    "No se realizará ningún borrado permanente.\n"
                    "¿Deseas continuar?"
                ),
            )
            if not confirmed:
                return

        summary = execute_quarantine(records, dry_run=dry_run)
        if not dry_run:
            self._render_current_group()
        self._show_summary_dialog(summary)

    def _apply_current_group(self) -> None:
        group = self._groups[self._current_index]
        self._run_action(group.files, "este grupo")

    def _apply_all_groups(self) -> None:
        all_records = [rec for grp in self._groups for rec in grp.files]
        self._run_action(all_records, "todos los grupos")

    def _show_summary_dialog(self, summary: QuarantineSummary) -> None:
        dlg = ctk.CTkToplevel(self)
        title = "Resumen de simulación (Solo lectura)" if summary.dry_run else "Resumen de cuarentena"
        dlg.title(title)
        dlg.geometry("680x440")
        dlg.transient(self)
        dlg.grab_set()

        header_text = (
            f"Simulación completada: {summary.moved_count:,} archivos "
            f"({format_size(summary.total_bytes)}) se moverían a {QUARANTINE_DIR_NAME}."
            if summary.dry_run
            else f"Cuarentena completada: {summary.moved_count:,} archivos "
            f"({format_size(summary.total_bytes)}) movidos a {QUARANTINE_DIR_NAME}."
        )
        ctk.CTkLabel(
            dlg,
            text=header_text,
            font=ctk.CTkFont(size=14, weight="bold"),
            wraplength=640,
            justify="left",
        ).pack(fill="x", padx=16, pady=(14, 8))

        box = ctk.CTkTextbox(dlg, wrap="word")
        box.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        lines: list[str] = []
        if summary.per_drive_counts:
            lines.append("Por unidad:")
            for drive, count in sorted(summary.per_drive_counts.items()):
                lines.append(f"  • {drive}  ->  {count:,} archivo(s)")
            lines.append("")

        if summary.sample_moves:
            heading = (
                "Vista previa de movimientos (primeros 20):"
                if summary.dry_run
                else "Archivos movidos (primeros 20):"
            )
            lines.append(heading)
            for src, dst in summary.sample_moves:
                lines.append(f"  {src}")
                lines.append(f"    ↳ {dst}")
            lines.append("")

        if summary.errors:
            lines.append(f"Errores ({len(summary.errors)}):")
            for err in summary.errors[:30]:
                lines.append(f"  • {err}")

        if not lines:
            lines.append("Sin operaciones registradas.")

        box.insert("1.0", "\n".join(lines))
        box.configure(state="disabled")

        ctk.CTkButton(dlg, text="Cerrar", width=110, command=dlg.destroy).pack(pady=(0, 14))

    def _on_close(self) -> None:
        self._clear_cards()
        self.destroy()
