# NoteFlow

A lightweight, self-hosted rich-text notebook web app built with **Flask**, **SQLite**, and **Quill.js**.

## Features
- **Rich Text Editor**: Formatting, fonts, sizes, checklists, blockquotes, links, and syntax-highlighted code blocks (with **Copy** and **Delete** controls) powered by Quill.js & Highlight.js.
- **4 Color Themes**: Emerald & Gold, Midnight Dark, Minimal Light, and Warm Sepia (saved in `localStorage`).
- **4 Page Formats**: Ruled Paper, Dot Grid, Square Grid, and Clean Blank.
- **Auto-Save & Search**: Debounced auto-save (`Ctrl+S` / `Cmd+S` supported), live word counter, and instant search across titles and note text.
- **Image Uploads**: Upload, paste, or drop images directly into notes (stored in `notebook/static/uploads/`).
- **Trash & Recovery**: Soft-delete notes to Trash, restore them anytime, or empty Trash permanently.
- **A4 PDF Export**: Print or save notes as A4 PDFs while preserving your selected theme and page format.

## Setup & Run
```bash
cd notebook
python -m venv .venv
# Windows:
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```
Then open `http://127.0.0.1:5000` in your browser.
