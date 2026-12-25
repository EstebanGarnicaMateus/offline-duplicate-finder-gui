"""Ventana principal minimalista para seleccion de unidades y escaneo en segundo plano."""

from __future__ import annotations

import os
import queue
import threading
from tkinter import filedialog, messagebox

import customtkinter as ctk

from app.config import APP_TITLE
from app.models import DuplicateGroup, ScanProgress
from app.pipeline import run_scan_pipeline
from app.scanner import get_windows_drives, normalize_and_prune_roots
from app.ui.review_window import ReviewWindow


class MainWindow(ctk.CTk):
    """Interfaz principal 100% local y en RAM."""

    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.title(APP_TITLE)
        self.geometry("780x650")
        self.minsize(680, 560)

        self._selected_paths: list[str] = []
        self._queue: queue.Queue = queue.Queue()
        self._cancel_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._scanning = False
        self._last_groups: list[DuplicateGroup] = []
        self._review_win: ReviewWindow | None = None

        # Variables de estado (Modo Simulacion ACTIVADO por defecto).
        self._var_exact = ctk.BooleanVar(value=True)
        self._var_images = ctk.BooleanVar(value=True)
        self._var_videos = ctk.BooleanVar(value=True)
        self._var_dry_run = ctk.BooleanVar(value=True)

        self._build_ui()
        self._refresh_drives()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Encabezado.
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text=APP_TITLE,
            font=ctk.CTkFont(size=22, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            header,
            text="100% Offline  •  Solo en RAM  •  Sin caché, sin SQLite, sin EXIF",
            font=ctk.CTkFont(size=12),
            text_color=("gray35", "gray70"),
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        # Barra de unidades detectadas.
        drives_card = ctk.CTkFrame(self)
        drives_card.grid(row=1, column=0, sticky="ew", padx=20, pady=(4, 8))
        drives_card.grid_columnconfigure(0, weight=1)

        drives_top = ctk.CTkFrame(drives_card, fg_color="transparent")
        drives_top.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))
        drives_top.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            drives_top,
            text="Unidades detectadas (clic para agregar):",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        self._btn_refresh_drives = ctk.CTkButton(
            drives_top,
            text="↻ Actualizar unidades",
            width=150,
            height=28,
            command=self._refresh_drives,
        )
        self._btn_refresh_drives.grid(row=0, column=1, sticky="e")

        self._drives_bar = ctk.CTkFrame(drives_card, fg_color="transparent")
        self._drives_bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(2, 10))

        # Lista de rutas seleccionadas.
        paths_card = ctk.CTkFrame(self)
        paths_card.grid(row=2, column=0, sticky="nsew", padx=20, pady=4)
        paths_card.grid_columnconfigure(0, weight=1)
        paths_card.grid_rowconfigure(1, weight=1)

        paths_top = ctk.CTkFrame(paths_card, fg_color="transparent")
        paths_top.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))
        paths_top.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            paths_top,
            text="Discos y carpetas a analizar:",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        self._btn_add_folder = ctk.CTkButton(
            paths_top,
            text="+ Agregar carpeta",
            width=138,
            height=28,
            command=self._add_folder_dialog,
        )
        self._btn_add_folder.grid(row=0, column=1, padx=(0, 8))

        self._btn_clear_paths = ctk.CTkButton(
            paths_top,
            text="Limpiar lista",
            width=102,
            height=28,
            fg_color=("gray70", "gray30"),
            hover_color=("gray60", "gray40"),
            command=self._clear_paths,
        )
        self._btn_clear_paths.grid(row=0, column=2)

        self._paths_list = ctk.CTkScrollableFrame(paths_card, height=130)
        self._paths_list.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 10))
        self._paths_list.grid_columnconfigure(0, weight=1)
        self._render_selected_paths()

        # Opciones de motor y modo seguro.
        opts_card = ctk.CTkFrame(self)
        opts_card.grid(row=3, column=0, sticky="ew", padx=20, pady=8)
        opts_card.grid_columnconfigure(0, weight=1)

        stages_row = ctk.CTkFrame(opts_card, fg_color="transparent")
        stages_row.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))

        self._chk_exact = ctk.CTkCheckBox(
            stages_row, text="Etapa 1: Exactos", variable=self._var_exact
        )
        self._chk_exact.pack(side="left", padx=(0, 18))

        self._chk_images = ctk.CTkCheckBox(
            stages_row, text="Etapa 2: Imágenes", variable=self._var_images
        )
        self._chk_images.pack(side="left", padx=(0, 18))

        self._chk_videos = ctk.CTkCheckBox(
            stages_row, text="Etapa 3: Videos", variable=self._var_videos
        )
        self._chk_videos.pack(side="left")

        mode_row = ctk.CTkFrame(opts_card, fg_color="transparent")
        mode_row.grid(row=1, column=0, sticky="ew", padx=12, pady=(2, 4))

        self._sw_dry_run = ctk.CTkSwitch(
            mode_row,
            text="Modo Simulación / Solo lectura (seguro, activado por defecto)",
            variable=self._var_dry_run,
            progress_color="#2e7d32",
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self._sw_dry_run.pack(side="left")

        ctk.CTkLabel(
            opts_card,
            text=(
                "Excluidas automáticamente: Windows, Program Files, Program Files (x86), "
                "ProgramData, AppData, $Recycle.Bin, System Volume Information, _CUARENTENA_DUPLICADOS"
            ),
            font=ctk.CTkFont(size=11),
            text_color=("gray40", "gray65"),
            wraplength=700,
            justify="left",
        ).grid(row=2, column=0, sticky="w", padx=12, pady=(2, 10))

        # Progreso y controles de ejecucion.
        prog_card = ctk.CTkFrame(self)
        prog_card.grid(row=4, column=0, sticky="ew", padx=20, pady=(4, 16))
        prog_card.grid_columnconfigure(0, weight=1)

        info_row = ctk.CTkFrame(prog_card, fg_color="transparent")
        info_row.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))
        info_row.grid_columnconfigure(0, weight=1)

        self._lbl_stage = ctk.CTkLabel(
            info_row,
            text="Listo para iniciar",
            font=ctk.CTkFont(size=13, weight="bold"),
            anchor="w",
        )
        self._lbl_stage.grid(row=0, column=0, sticky="w")

        self._lbl_speed = ctk.CTkLabel(
            info_row,
            text="",
            font=ctk.CTkFont(size=12),
            text_color=("gray35", "gray70"),
            anchor="e",
        )
        self._lbl_speed.grid(row=0, column=1, sticky="e")

        self._lbl_detail = ctk.CTkLabel(
            prog_card,
            text="Agrega uno o más discos/carpetas y presiona «Iniciar escaneo».",
            font=ctk.CTkFont(size=12),
            text_color=("gray35", "gray70"),
            anchor="w",
        )
        self._lbl_detail.grid(row=1, column=0, sticky="w", padx=12, pady=(0, 6))

        self._progress_bar = ctk.CTkProgressBar(prog_card)
        self._progress_bar.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 12))
        self._progress_bar.set(0.0)
        self._progress_indeterminate = False

        btn_row = ctk.CTkFrame(prog_card, fg_color="transparent")
        btn_row.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 12))

        self._btn_start = ctk.CTkButton(
            btn_row,
            text="Iniciar escaneo",
            height=36,
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._start_scan,
        )
        self._btn_start.pack(side="left", padx=(0, 10))

        self._btn_cancel = ctk.CTkButton(
            btn_row,
            text="Cancelar",
            width=110,
            height=36,
            fg_color="#b71c1c",
            hover_color="#8e1313",
            state="disabled",
            command=self._cancel_scan,
        )
        self._btn_cancel.pack(side="left", padx=(0, 10))

        self._btn_reopen_review = ctk.CTkButton(
            btn_row,
            text="Abrir última revisión",
            width=160,
            height=36,
            fg_color=("gray70", "gray30"),
            hover_color=("gray60", "gray40"),
            state="disabled",
            command=self._open_review_window,
        )
        self._btn_reopen_review.pack(side="right")

    def _refresh_drives(self) -> None:
        for child in self._drives_bar.winfo_children():
            child.destroy()

        drives = get_windows_drives()
        if not drives:
            ctk.CTkLabel(
                self._drives_bar,
                text="No se detectaron unidades.",
                font=ctk.CTkFont(size=12),
            ).pack(side="left")
            return

        for drive in drives:
            btn = ctk.CTkButton(
                self._drives_bar,
                text=f"+ {drive}",
                width=78,
                height=28,
                fg_color=("gray80", "gray28"),
                text_color=("gray10", "gray95"),
                hover_color=("gray70", "gray38"),
                command=lambda d=drive: self._add_path(d),
            )
            btn.pack(side="left", padx=(0, 8), pady=2)

    def _add_path(self, path: str) -> None:
        if self._scanning:
            return
        if not path or not os.path.isdir(path):
            messagebox.showwarning(APP_TITLE, f"La ruta no existe o no es accesible:\n{path}")
            return
        normalized = normalize_and_prune_roots(self._selected_paths + [path])
        self._selected_paths = normalized
        self._render_selected_paths()

    def _add_folder_dialog(self) -> None:
        if self._scanning:
            return
        folder = filedialog.askdirectory(title="Seleccionar carpeta para analizar")
        if folder:
            self._add_path(folder)

    def _remove_path(self, path: str) -> None:
        if self._scanning:
            return
        key = os.path.normcase(path)
        self._selected_paths = [p for p in self._selected_paths if os.path.normcase(p) != key]
        self._render_selected_paths()

    def _clear_paths(self) -> None:
        if self._scanning:
            return
        self._selected_paths.clear()
        self._render_selected_paths()

    def _render_selected_paths(self) -> None:
        for child in self._paths_list.winfo_children():
            child.destroy()

        if not self._selected_paths:
            ctk.CTkLabel(
                self._paths_list,
                text="Ninguna unidad o carpeta seleccionada todavía.",
                font=ctk.CTkFont(size=12),
                text_color=("gray45", "gray60"),
            ).grid(row=0, column=0, sticky="w", padx=8, pady=12)
            return

        for idx, path in enumerate(self._selected_paths):
            row = ctk.CTkFrame(self._paths_list, fg_color=("gray90", "gray20"))
            row.grid(row=idx, column=0, sticky="ew", padx=4, pady=3)
            row.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                row,
                text=path,
                font=ctk.CTkFont(size=12),
                anchor="w",
            ).grid(row=0, column=0, sticky="ew", padx=10, pady=6)

            ctk.CTkButton(
                row,
                text="Quitar",
                width=68,
                height=24,
                fg_color=("gray72", "gray32"),
                hover_color=("#c62828", "#8e1313"),
                command=lambda p=path: self._remove_path(p),
            ).grid(row=0, column=1, padx=8, pady=5)

    def _set_controls_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        self._btn_start.configure(state=state)
        self._btn_add_folder.configure(state=state)
        self._btn_clear_paths.configure(state=state)
        self._btn_refresh_drives.configure(state=state)
        self._chk_exact.configure(state=state)
        self._chk_images.configure(state=state)
        self._chk_videos.configure(state=state)
        self._btn_cancel.configure(state="disabled" if enabled else "normal")
        if enabled and self._last_groups:
            self._btn_reopen_review.configure(state="normal")
        else:
            self._btn_reopen_review.configure(state="disabled")

    def _start_scan(self) -> None:
        if self._scanning:
            return
        if not self._selected_paths:
            messagebox.showinfo(APP_TITLE, "Agrega al menos una unidad o carpeta para escanear.")
            return
        if not (self._var_exact.get() or self._var_images.get() or self._var_videos.get()):
            messagebox.showinfo(APP_TITLE, "Activa al menos una etapa de detección.")
            return

        # Limpiar resultados anteriores de RAM antes del nuevo escaneo.
        if self._review_win is not None and self._review_win.winfo_exists():
            self._review_win.destroy()
            self._review_win = None
        self._last_groups = []

        self._cancel_event = threading.Event()
        self._scanning = True
        self._set_controls_enabled(False)
        self._lbl_stage.configure(text="Iniciando escaneo...")
        self._lbl_detail.configure(text="Preparando lectura local en RAM")
        self._lbl_speed.configure(text="")
        self._set_progress(-1.0)

        roots = list(self._selected_paths)
        en_exact = bool(self._var_exact.get())
        en_images = bool(self._var_images.get())
        en_videos = bool(self._var_videos.get())

        def progress_cb(prog: ScanProgress) -> None:
            self._queue.put(("progress", prog))

        def worker() -> None:
            try:
                groups = run_scan_pipeline(
                    roots=roots,
                    enable_exact=en_exact,
                    enable_images=en_images,
                    enable_videos=en_videos,
                    cancel_event=self._cancel_event,
                    progress_cb=progress_cb,
                )
                self._queue.put(("done", groups))
            except Exception as exc:
                self._queue.put(("error", str(exc)))

        self._worker_thread = threading.Thread(target=worker, daemon=True)
        self._worker_thread.start()
        self.after(100, self._poll_queue)

    def _cancel_scan(self) -> None:
        if not self._scanning:
            return
        self._cancel_event.set()
        self._btn_cancel.configure(state="disabled")
        self._lbl_stage.configure(text="Cancelando...")
        self._lbl_detail.configure(text="Deteniendo procesos en curso de forma segura.")

    def _set_progress(self, fraction: float) -> None:
        if fraction < 0:
            if not self._progress_indeterminate:
                self._progress_bar.configure(mode="indeterminate")
                self._progress_bar.start()
                self._progress_indeterminate = True
        else:
            if self._progress_indeterminate:
                self._progress_bar.stop()
                self._progress_bar.configure(mode="determinate")
                self._progress_indeterminate = False
            self._progress_bar.set(max(0.0, min(1.0, fraction)))

    def _poll_queue(self) -> None:
        last_progress: ScanProgress | None = None
        finished = False
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "progress":
                    last_progress = payload
                elif kind == "done":
                    finished = True
                    self._handle_scan_done(payload)
                    break
                elif kind == "error":
                    finished = True
                    self._handle_scan_error(payload)
                    break
        except queue.Empty:
            pass

        if last_progress is not None and not finished:
            self._lbl_stage.configure(text=last_progress.stage)
            self._lbl_detail.configure(text=last_progress.detail)
            self._lbl_speed.configure(text=last_progress.speed_text)
            self._set_progress(last_progress.fraction)

        if not finished and self._scanning:
            self.after(100, self._poll_queue)

    def _handle_scan_done(self, groups: list[DuplicateGroup]) -> None:
        self._scanning = False
        self._set_progress(1.0 if not self._cancel_event.is_set() else 0.0)
        if self._cancel_event.is_set():
            self._last_groups = []
            self._set_controls_enabled(True)
            self._lbl_stage.configure(text="Escaneo cancelado")
            self._lbl_detail.configure(text="No se realizó ningún cambio en tus discos.")
            self._lbl_speed.configure(text="")
            return

        self._last_groups = groups
        self._set_controls_enabled(True)
        self._lbl_speed.configure(text="")
        if not groups:
            self._lbl_stage.configure(text="Escaneo finalizado")
            self._lbl_detail.configure(text="No se encontraron archivos duplicados.")
            messagebox.showinfo(APP_TITLE, "No se encontraron archivos duplicados.")
            return

        total_files = sum(len(g.files) for g in groups)
        self._lbl_stage.configure(text="Escaneo finalizado")
        self._lbl_detail.configure(
            text=f"{len(groups):,} grupos encontrados ({total_files:,} archivos involucrados)."
        )
        self._open_review_window()

    def _handle_scan_error(self, message: str) -> None:
        self._scanning = False
        self._set_progress(0.0)
        self._set_controls_enabled(True)
        self._lbl_stage.configure(text="Error durante el escaneo")
        self._lbl_detail.configure(text=message)
        self._lbl_speed.configure(text="")
        messagebox.showerror(APP_TITLE, f"Ocurrió un error durante el escaneo:\n{message}")

    def _open_review_window(self) -> None:
        if not self._last_groups:
            return
        if self._review_win is not None and self._review_win.winfo_exists():
            self._review_win.lift()
            self._review_win.focus()
            return
        self._review_win = ReviewWindow(
            master=self,
            groups=self._last_groups,
            dry_run_var=self._var_dry_run,
        )

    def _on_close(self) -> None:
        self._cancel_event.set()
        self._last_groups.clear()
        self.destroy()
