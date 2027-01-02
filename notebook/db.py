import sqlite3
from contextlib import closing
from pathlib import Path

DB_PATH = Path(__file__).with_name("notes.db")


def get_connection():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def run(sql, args=()):
    with closing(get_connection()) as con, con:
        cur = con.execute(sql, args)
        return [dict(r) for r in cur.fetchall()], cur.lastrowid


def init_db():
    with closing(get_connection()) as con, con:
        # Preserve existing NoteFlow notes table and migrate safely
        con.execute(
            """CREATE TABLE IF NOT EXISTS notes(
                id INTEGER PRIMARY KEY,
                title TEXT,
                content TEXT,
                plain TEXT,
                updated TEXT DEFAULT CURRENT_TIMESTAMP,
                deleted_at TEXT
            )"""
        )
        cols = [r["name"] for r in con.execute("PRAGMA table_info(notes)").fetchall()]
        if "deleted_at" not in cols:
            con.execute("ALTER TABLE notes ADD COLUMN deleted_at TEXT")

        # Study Roadmaps
        con.execute(
            """CREATE TABLE IF NOT EXISTS study_roadmaps(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                daily_study_minutes INTEGER NOT NULL DEFAULT 180,
                weekly_study_days TEXT NOT NULL DEFAULT '0,1,2,3,4,5',
                revision_intervals TEXT NOT NULL DEFAULT '1,3,7,15,30',
                weekly_test_day INTEGER DEFAULT 6,
                time_distribution TEXT DEFAULT '{"core":120,"general":45,"revision":15}',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )"""
        )

        # Uploaded Syllabus PDFs
        con.execute(
            """CREATE TABLE IF NOT EXISTS syllabus_files(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                roadmap_id INTEGER,
                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL,
                extraction_status TEXT NOT NULL DEFAULT 'pending',
                raw_text TEXT DEFAULT '',
                error_message TEXT DEFAULT '',
                extracted_at TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(roadmap_id) REFERENCES study_roadmaps(id) ON DELETE CASCADE
            )"""
        )

        # Study Subjects
        con.execute(
            """CREATE TABLE IF NOT EXISTS study_subjects(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                roadmap_id INTEGER NOT NULL,
                subject_name TEXT NOT NULL,
                description TEXT DEFAULT '',
                display_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(roadmap_id) REFERENCES study_roadmaps(id) ON DELETE CASCADE
            )"""
        )

        # Study Topics
        con.execute(
            """CREATE TABLE IF NOT EXISTS study_topics(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                parent_topic_id INTEGER,
                chapter_name TEXT DEFAULT '',
                topic_name TEXT NOT NULL,
                subtopics TEXT DEFAULT '',
                description TEXT DEFAULT '',
                estimated_minutes INTEGER NOT NULL DEFAULT 60,
                priority TEXT NOT NULL DEFAULT 'medium',
                display_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(subject_id) REFERENCES study_subjects(id) ON DELETE CASCADE,
                FOREIGN KEY(parent_topic_id) REFERENCES study_topics(id) ON DELETE SET NULL
            )"""
        )

        # Daily Study Tasks
        con.execute(
            """CREATE TABLE IF NOT EXISTS daily_study_tasks(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                roadmap_id INTEGER NOT NULL,
                topic_id INTEGER,
                task_type TEXT NOT NULL DEFAULT 'study',
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                scheduled_date TEXT NOT NULL,
                planned_minutes INTEGER NOT NULL DEFAULT 60,
                actual_minutes INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                started_at TEXT,
                completed_at TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(roadmap_id) REFERENCES study_roadmaps(id) ON DELETE CASCADE,
                FOREIGN KEY(topic_id) REFERENCES study_topics(id) ON DELETE CASCADE
            )"""
        )

        # Topic Revisions
        con.execute(
            """CREATE TABLE IF NOT EXISTS topic_revisions(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic_id INTEGER NOT NULL,
                roadmap_id INTEGER NOT NULL,
                revision_number INTEGER NOT NULL,
                scheduled_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                completed_at TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(topic_id, revision_number),
                FOREIGN KEY(topic_id) REFERENCES study_topics(id) ON DELETE CASCADE,
                FOREIGN KEY(roadmap_id) REFERENCES study_roadmaps(id) ON DELETE CASCADE
            )"""
        )

        # Mock Tests
        con.execute(
            """CREATE TABLE IF NOT EXISTS mock_tests(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                roadmap_id INTEGER NOT NULL,
                subject_id INTEGER,
                test_name TEXT NOT NULL,
                test_type TEXT NOT NULL DEFAULT 'weekly',
                test_date TEXT NOT NULL,
                total_marks REAL NOT NULL DEFAULT 100,
                obtained_marks REAL,
                percentage REAL,
                remarks TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(roadmap_id) REFERENCES study_roadmaps(id) ON DELETE CASCADE,
                FOREIGN KEY(subject_id) REFERENCES study_subjects(id) ON DELETE SET NULL
            )"""
        )

        # Study Sessions (Focus Timer Logs)
        con.execute(
            """CREATE TABLE IF NOT EXISTS study_sessions(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT,
                duration_minutes REAL NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(task_id) REFERENCES daily_study_tasks(id) ON DELETE CASCADE
            )"""
        )

        # Link Roadmap Topics <-> Existing NoteFlow Notes
        con.execute(
            """CREATE TABLE IF NOT EXISTS roadmap_notes(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic_id INTEGER NOT NULL,
                note_id INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(topic_id, note_id),
                FOREIGN KEY(topic_id) REFERENCES study_topics(id) ON DELETE CASCADE,
                FOREIGN KEY(note_id) REFERENCES notes(id) ON DELETE CASCADE
            )"""
        )

        # Indexes for fast queries
        indexes = [
            "CREATE INDEX IF NOT EXISTS idx_subjects_roadmap ON study_subjects(roadmap_id, display_order)",
            "CREATE INDEX IF NOT EXISTS idx_topics_subject ON study_topics(subject_id, display_order)",
            "CREATE INDEX IF NOT EXISTS idx_tasks_roadmap_date ON daily_study_tasks(roadmap_id, scheduled_date)",
            "CREATE INDEX IF NOT EXISTS idx_tasks_topic ON daily_study_tasks(topic_id)",
            "CREATE INDEX IF NOT EXISTS idx_revisions_roadmap_date ON topic_revisions(roadmap_id, scheduled_date)",
            "CREATE INDEX IF NOT EXISTS idx_tests_roadmap_date ON mock_tests(roadmap_id, test_date)",
            "CREATE INDEX IF NOT EXISTS idx_sessions_task ON study_sessions(task_id)",
            "CREATE INDEX IF NOT EXISTS idx_roadmap_notes_topic ON roadmap_notes(topic_id)",
        ]
        for idx_sql in indexes:
            con.execute(idx_sql)
