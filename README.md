# Offline Duplicate Finder GUI (100% Local Python Desktop App)

A minimalist, **100% offline Windows desktop application** written in **Python** to scan multiple folders/drives, detect both exact binary duplicates and perceptually similar media, review side-by-side previews, and quarantine discarded copies safely with zero cloud calls.

## Key Engineering Highlights
- **Zero Cloud / Zero Telemetry:** Strictly local execution—no external APIs, no internet access, no tracking.
- **Modular Pipeline Architecture:**
  - `scanner.py` — Multi-directory file tree discovery.
  - `exact_matcher.py` — Byte-size pre-filtering + binary hash verification.
  - `media_hasher.py` — Perceptual similarity matching for images/media of different quality or resolution.
  - `scorer.py` — Automatic ranking to suggest keeping the highest-quality original.
  - `quarantine.py` — Non-destructive quarantine workflow (never auto-deletes files permanently).
- **Desktop GUI (`app/ui/`):** Interactive `main_window.py` and `review_window.py` with thumbnail previews (`previews.py`).

## Tech Stack
- **Language:** Python 3.10+
- **GUI & Media:** Tkinter / CustomTkinter, Pillow (see `requirements.txt`)

## Quickstart
```powershell
pip install -r requirements.txt
python main.py
```

## Author
**Esteban Garnica Mateus** — Physicist | Process Automation Specialist & Data Analyst  
[LinkedIn](https://www.linkedin.com/in/esteban-garnica-mateus/) · [GitHub](https://github.com/EstebanGarnicaMateus)
