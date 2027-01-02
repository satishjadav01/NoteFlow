# NoteFlow

A lightweight, self-hosted rich-text notebook and **Study Roadmap & Daily Learning Management System** built with **Flask**, **SQLite**, and **Quill.js**. All frontend assets (`quill.js`, `highlight.min.js`, `roadmap.js`, `roadmap.css`) are bundled locally so it works completely offline and over your local Wi-Fi network.

## Features

### Notebook (Quill.js)
- **Rich Text & Code Editor**: Formatting, custom fonts & sizes (`12px`–`48px`), checklists, blockquotes, links, and syntax-highlighted code blocks with **Copy** and **Delete** buttons.
- **Question & Answer (`Q` / `A`) Quick Formats**:
  - **`Q`** (`Shift + Q` / `Alt + Q`): **25px Bold Georgia (Black)** with auto-numbered questions (`Q1. `, `Q2. `, ...).
  - **`A`** (`Shift + A` / `Alt + A`): **19px Verdana (Blue)** with an **`A: `** prefix.
- **4 Color Themes & 4 Page Formats**: *Emerald & Gold*, *Midnight Dark*, *Minimal Light*, *Warm Sepia*; *Ruled Paper*, *Dot Grid*, *Square Grid*, *Clean Blank* (saved in `localStorage`).
- **Auto-Save, Search, Image Uploads, Trash & A4 PDF Export**.

### Study Roadmap & Daily Learning Tracker
- **10-Section Learning Dashboard**: Dashboard, Upload Syllabus PDF, Create Roadmap, Daily Study Plan, Calendar View (Monthly), All Topics, Revision Planner, Mock Tests, Progress Analytics, and Roadmap Settings.
- **Offline PDF Syllabus Extraction**: Upload PDFs via drag-and-drop or file picker (`pypdf`, with optional `pytesseract` OCR fallback), edit/add/delete/reorder subjects and topics before generating a schedule.
- **Automatic Date-Wise Roadmap Generator**: Distributes topics across study days within your start/end dates, adds daily revision, weekly tests/catch-up, and final mock/revision days, and warns if capacity is exceeded without dropping topics.
- **Daily Plan & Focus Timer**: Start/Complete/Skip/Reschedule tasks, track actual focus minutes vs. planned minutes, and customize daily time distribution.
- **Spaced Repetition Revisions**: Auto-generates `1, 3, 7, 15, 30`-day revisions when topics are completed (duplicate-safe).
- **Mock Tests & Analytics**: Log weekly/subject/full-syllabus scores, auto-calculate percentages, view weak subjects, and track subject-wise & weekly completion.
- **Quill.js Note Integration**: Create, open, or attach NoteFlow notes directly to any roadmap topic.

## Project Structure
```text
mari-notebook/
├── README.md
└── notebook/
    ├── app.py                # Flask server, NoteFlow APIs & blueprint registration
    ├── db.py                 # SQLite connection, foreign keys, and safe migrations
    ├── syllabus_parser.py    # Offline PDF validation, text extraction & hierarchy parser
    ├── roadmap_generator.py  # Offline date-wise study schedule generator
    ├── roadmap_routes.py     # Study Roadmap REST APIs
    ├── requirements.txt      # Python dependencies (flask, pypdf)
    ├── static/               # Bundled Quill.js, Highlight.js, roadmap.css/js, uploads/
    └── templates/
        └── index.html        # NoteFlow & Study Roadmap UI
```

## Setup & Run

### First-time Setup
```bash
cd notebook
python -m venv .venv
# Windows (Git Bash):
source .venv/Scripts/activate
# Windows (PowerShell):
# .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Run the App (from repo root)
- **Git Bash**:
  ```bash
  notebook/.venv/Scripts/python.exe notebook/app.py
  ```
- **PowerShell**:
  ```powershell
  notebook\.venv\Scripts\python.exe notebook\app.py
  ```

Open **http://127.0.0.1:5000** on your computer, or **`http://<your-local-ip>:5000`** from another device on the same Wi-Fi network.

## API Overview

### Notes
| Endpoint | Method | Description |
| --- | --- | --- |
| `/` | `GET` | Render NoteFlow web app |
| `/api/notes` | `GET` / `POST` | List/search notes (`?q=`, `?trash=1`) or create note |
| `/api/notes/<id>` | `GET` / `PUT` / `PATCH` / `DELETE` | Read, save, rename, or soft/permanently delete note |
| `/api/notes/<id>/restore` | `POST` | Restore a trashed note |
| `/api/trash` | `DELETE` | Empty Trash permanently |
| `/api/upload` | `POST` | Upload an image to `static/uploads/` |

### Study Roadmap
| Endpoint | Method | Description |
| --- | --- | --- |
| `/api/roadmaps` | `GET` / `POST` | List or create roadmaps |
| `/api/roadmaps/<id>` | `GET` / `PUT` / `DELETE` | Get, update, or delete a roadmap |
| `/api/roadmaps/upload-syllabus` | `POST` | Upload & extract syllabus PDF |
| `/api/roadmaps/<id>/syllabus` | `GET` | Get syllabus files & parsed subjects/topics |
| `/api/roadmaps/<id>/extract` | `POST` | Save reviewed subjects/topics or re-extract |
| `/api/roadmaps/<id>/subjects` | `GET` / `POST` | List or add subjects |
| `/api/roadmaps/<id>/topics` | `GET` / `POST` | Search/filter/sort or add topics |
| `/api/topics/<id>` | `PUT` / `DELETE` | Edit or delete a topic |
| `/api/roadmaps/<id>/generate` | `POST` | Generate date-wise schedule |
| `/api/roadmaps/<id>/daily` | `GET` | Get tasks, revisions & overdue items for `?date=` |
| `/api/roadmaps/<id>/calendar` | `GET` | Get tasks, revisions & tests for `?start=&end=` |
| `/api/tasks` | `POST` | Add custom study task |
| `/api/tasks/<id>/status` | `PATCH` | Update task status & auto-generate revisions |
| `/api/tasks/<id>/reschedule` | `POST` | Reschedule task date |
| `/api/tasks/<id>/sessions` | `POST` | Log focus timer minutes |
| `/api/roadmaps/<id>/revisions` | `GET` | List spaced repetition revisions |
| `/api/revisions/<id>/status` | `PATCH` | Update revision status |
| `/api/roadmaps/<id>/tests` | `GET` / `POST` | List or add mock tests |
| `/api/tests/<id>` | `PUT` / `DELETE` | Update test score or delete test |
| `/api/roadmaps/<id>/analytics` | `GET` | Get completion %, hours, weak subjects & trends |
| `/api/roadmaps/<id>/reminders` | `GET` | Get in-app reminders |
| `/api/topics/<id>/notes` | `GET` / `POST` | List, create, or attach NoteFlow notes for a topic |
