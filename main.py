"""Punto de entrada principal de Buscador de Duplicados Offline."""

from __future__ import annotations

import multiprocessing
import sys

# Evita crear archivos .pyc en disco incluso si se ejecuta sin -B.
sys.dont_write_bytecode = True


def main() -> None:
    from app.ui.main_window import MainWindow

    app = MainWindow()
    app.mainloop()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
