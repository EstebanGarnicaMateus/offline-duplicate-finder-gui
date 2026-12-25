# Offline Duplicate Finder GUI (Local Python Desktop App)

A minimalist, **100% offline Windows desktop application** written in **Python** to scan multiple folders or drives, detect exact binary duplicates and perceptually similar media, review side-by-side previews, and quarantine extra copies safely with zero cloud calls.

## Architecture

```mermaid
flowchart LR
    A[Select Folders / Drives] --> B[scanner.py Tree Walk]
    B --> C[exact_matcher.py Size + Hash]
    B --> D[media_hasher.py Perceptual Hash]
    C --> E[scorer.py Quality Ranking]
    D --> E
    E --> F[review_window.py Side-by-Side UI]
    F --> G[quarantine.py Safe Move]
```

## Key Highlights
- **Zero Cloud & Zero Disk Traces:** Runs entirely offline (`python -B main.py`) with hashes and previews kept in RAM and discarded when the app closes.
- **Modular Pipeline (`app/`):**
  - `scanner.py` — Multi-directory file tree discovery with Windows system folder exclusions.
  - `exact_matcher.py` — Byte-size pre-filtering followed by binary hash verification.
  - `media_hasher.py` — Perceptual similarity matching for resized or recompressed images/media.
  - `scorer.py` — Automatic ranking to suggest keeping the highest-quality original.
  - `quarantine.py` — Non-destructive quarantine workflow (simulation mode enabled by default; never permanently deletes files).
- **Desktop GUI (`app/ui/`):** `main_window.py` and `review_window.py` with thumbnail previews (`previews.py`).

## Tech Stack
- **Language:** Python 3.10+
- **Libraries:** `CustomTkinter`, `Pillow`, `ImageHash`, `OpenCV`, `NumPy` (see `requirements.txt`; optional `pillow-heif` for `.heic` photos)

## Quickstart
```powershell
pip install -r requirements.txt
python -B main.py
```
On Windows, you can also double-click `Iniciar_Duplicados.bat`.

## Author
**Esteban Garnica Mateus** — Physicist · Junior Data Analyst & Process Automation  
[Portfolio](https://estebangarnicamateus.github.io/) · [LinkedIn](https://www.linkedin.com/in/esteban-garnica-mateus/) · [GitHub](https://github.com/EstebanGarnicaMateus)
