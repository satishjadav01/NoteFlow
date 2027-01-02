import json
from contextlib import closing
from datetime import date, datetime, timedelta
from flask import Blueprint, jsonify, request

from db import get_connection, run
from roadmap_generator import generate_schedule_plan, parse_iso_date
from syllabus_parser import (
    SYLLABUS_UPLOAD_DIR,
    extract_text_from_pdf,
    parse_syllabus_hierarchy,
    save_uploaded_pdf,
)

roadmap_bp = Blueprint("roadmap", __name__)

VALID_TASK_STATUSES = {"pending", "in_progress", "completed", "skipped"}
VALID_REV_STATUSES = {"pending", "completed", "skipped"}


def _today_iso():
    return date.today().isoformat()


def _create_revisions_for_topic(con, roadmap_id: int, topic_id: int, base_date_str: str):
    row = con.execute(
        "SELECT revision_intervals, end_date FROM study_roadmaps WHERE id=?",
        (roadmap_id,),
    ).fetchone()
    if not row:
        return
    intervals_raw = row["revision_intervals"] or "1,3,7,15,30"
    intervals = []
    for part in intervals_raw.split(","):
        part = part.strip()
        if part.isdigit() and int(part) > 0:
            intervals.append(int(part))
    if not intervals:
        intervals = [1, 3, 7, 15, 30]

    base_d = parse_iso_date(base_date_str)
    for idx, days_offset in enumerate(intervals, start=1):
        rev_date = (base_d + timedelta(days=days_offset)).isoformat()
        con.execute(
            """INSERT OR IGNORE INTO topic_revisions
               (topic_id, roadmap_id, revision_number, scheduled_date, status)
               VALUES (?, ?, ?, ?, 'pending')""",
            (topic_id, roadmap_id, idx, rev_date),
        )


# -------------------- Roadmaps --------------------


@roadmap_bp.get("/api/roadmaps")
def list_roadmaps():
    rows = run(
        """SELECT r.*,
                  (SELECT COUNT(*) FROM study_subjects s WHERE s.roadmap_id = r.id) AS subject_count,
                  (SELECT COUNT(*) FROM study_topics t
                   JOIN study_subjects s ON s.id = t.subject_id
                   WHERE s.roadmap_id = r.id) AS topic_count,
                  (SELECT COUNT(DISTINCT t.id) FROM study_topics t
                   JOIN study_subjects s ON s.id = t.subject_id
                   JOIN daily_study_tasks dt ON dt.topic_id = t.id
                   WHERE s.roadmap_id = r.id AND dt.status = 'completed') AS completed_topic_count
           FROM study_roadmaps r
           ORDER BY r.updated_at DESC, r.id DESC"""
    )[0]
    return jsonify(rows)


@roadmap_bp.post("/api/roadmaps")
def create_roadmap():
    d = request.get_json() or {}
    name = (d.get("name") or "").strip()
    start_date = (d.get("start_date") or "").strip()
    end_date = (d.get("end_date") or "").strip()
    if not name or not start_date or not end_date:
        return jsonify(error="name, start_date, and end_date are required"), 400
    try:
        if parse_iso_date(end_date) < parse_iso_date(start_date):
            return jsonify(error="end_date must be on or after start_date"), 400
    except ValueError:
        return jsonify(error="Dates must be in YYYY-MM-DD format"), 400

    daily_mins = max(30, int(d.get("daily_study_minutes") or 180))
    weekly_days = str(d.get("weekly_study_days") or "0,1,2,3,4,5")
    rev_intervals = str(d.get("revision_intervals") or "1,3,7,15,30")
    weekly_test_day = d.get("weekly_test_day", 6)
    time_dist = d.get("time_distribution")
    if isinstance(time_dist, dict):
        time_dist = json.dumps(time_dist)
    elif not time_dist:
        time_dist = json.dumps({"core": int(daily_mins * 0.67), "general": int(daily_mins * 0.25), "revision": max(15, daily_mins - int(daily_mins * 0.67) - int(daily_mins * 0.25))})

    _, rid = run(
        """INSERT INTO study_roadmaps
           (name, description, start_date, end_date, daily_study_minutes,
            weekly_study_days, revision_intervals, weekly_test_day, time_distribution)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            name,
            (d.get("description") or "").strip(),
            start_date,
            end_date,
            daily_mins,
            weekly_days,
            rev_intervals,
            weekly_test_day,
            time_dist,
        ),
    )
    rows = run("SELECT * FROM study_roadmaps WHERE id=?", (rid,))[0]
    return jsonify(rows[0]), 201


@roadmap_bp.get("/api/roadmaps/<int:rid>")
def get_roadmap(rid):
    rows = run("SELECT * FROM study_roadmaps WHERE id=?", (rid,))[0]
    if not rows:
        return jsonify(error="Roadmap not found"), 404
    roadmap = rows[0]
    syllabus = run(
        "SELECT id, original_filename, extraction_status, error_message, extracted_at, created_at "
        "FROM syllabus_files WHERE roadmap_id=? ORDER BY id DESC LIMIT 1",
        (rid,),
    )[0]
    roadmap["latest_syllabus"] = syllabus[0] if syllabus else None
    return jsonify(roadmap)


@roadmap_bp.put("/api/roadmaps/<int:rid>")
def update_roadmap(rid):
    existing = run("SELECT * FROM study_roadmaps WHERE id=?", (rid,))[0]
    if not existing:
        return jsonify(error="Roadmap not found"), 404
    cur = existing[0]
    d = request.get_json() or {}
    name = (d.get("name") or cur["name"]).strip()
    start_date = (d.get("start_date") or cur["start_date"]).strip()
    end_date = (d.get("end_date") or cur["end_date"]).strip()
    try:
        if parse_iso_date(end_date) < parse_iso_date(start_date):
            return jsonify(error="end_date must be on or after start_date"), 400
    except ValueError:
        return jsonify(error="Invalid date format"), 400

    time_dist = d.get("time_distribution", cur["time_distribution"])
    if isinstance(time_dist, dict):
        time_dist = json.dumps(time_dist)

    run(
        """UPDATE study_roadmaps
           SET name=?, description=?, start_date=?, end_date=?,
               daily_study_minutes=?, weekly_study_days=?, revision_intervals=?,
               weekly_test_day=?, time_distribution=?, status=?,
               updated_at=CURRENT_TIMESTAMP
           WHERE id=?""",
        (
            name,
            d.get("description", cur["description"]),
            start_date,
            end_date,
            max(30, int(d.get("daily_study_minutes", cur["daily_study_minutes"]))),
            str(d.get("weekly_study_days", cur["weekly_study_days"])),
            str(d.get("revision_intervals", cur["revision_intervals"])),
            d.get("weekly_test_day", cur["weekly_test_day"]),
            time_dist,
            d.get("status", cur["status"]),
            rid,
        ),
    )
    return jsonify(run("SELECT * FROM study_roadmaps WHERE id=?", (rid,))[0][0])


@roadmap_bp.delete("/api/roadmaps/<int:rid>")
def delete_roadmap(rid):
    run("DELETE FROM study_roadmaps WHERE id=?", (rid,))
    return jsonify(ok=True)


# -------------------- PDF Syllabus Upload & Extraction --------------------


@roadmap_bp.post("/api/roadmaps/upload-syllabus")
def upload_syllabus():
    file = request.files.get("file") or request.files.get("pdf")
    roadmap_id = request.form.get("roadmap_id")
    rid = int(roadmap_id) if roadmap_id and roadmap_id.isdigit() else None

    try:
        original_name, stored_name, dest = save_uploaded_pdf(file)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    raw_text, status, err_msg = extract_text_from_pdf(dest)
    subjects = parse_syllabus_hierarchy(raw_text) if raw_text else []

    _, sf_id = run(
        """INSERT INTO syllabus_files
           (roadmap_id, original_filename, stored_filename, extraction_status, raw_text, error_message, extracted_at)
           VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)""",
        (rid, original_name, stored_name, status, raw_text, err_msg),
    )

    return jsonify(
        syllabus_file_id=sf_id,
        roadmap_id=rid,
        original_filename=original_name,
        extraction_status=status,
        error_message=err_msg,
        raw_text=raw_text,
        subjects=subjects,
    )


@roadmap_bp.get("/api/roadmaps/<int:rid>/syllabus")
def get_roadmap_syllabus(rid):
    files = run(
        "SELECT id, roadmap_id, original_filename, extraction_status, raw_text, error_message, extracted_at, created_at "
        "FROM syllabus_files WHERE roadmap_id=? ORDER BY id DESC",
        (rid,),
    )[0]
    subjects = _get_subjects_with_topics(rid)
    return jsonify(files=files, subjects=subjects)


@roadmap_bp.post("/api/roadmaps/<int:rid>/extract")
def save_extracted_syllabus(rid):
    roadmap = run("SELECT id FROM study_roadmaps WHERE id=?", (rid,))[0]
    if not roadmap:
        return jsonify(error="Roadmap not found"), 404

    d = request.get_json() or {}
    if d.get("reparse"):
        files = run(
            "SELECT id, stored_filename FROM syllabus_files WHERE roadmap_id=? ORDER BY id DESC LIMIT 1",
            (rid,),
        )[0]
        if not files:
            return jsonify(error="No uploaded syllabus PDF found for this roadmap"), 404
        pdf_path = SYLLABUS_UPLOAD_DIR / files[0]["stored_filename"]
        raw_text, status, err_msg = extract_text_from_pdf(pdf_path)
        subjects = parse_syllabus_hierarchy(raw_text) if raw_text else []
        run(
            "UPDATE syllabus_files SET extraction_status=?, raw_text=?, error_message=?, extracted_at=CURRENT_TIMESTAMP WHERE id=?",
            (status, raw_text, err_msg, files[0]["id"]),
        )
        return jsonify(extraction_status=status, error_message=err_msg, raw_text=raw_text, subjects=subjects)

    subjects_payload = d.get("subjects")
    if not isinstance(subjects_payload, list):
        return jsonify(error="subjects array is required"), 400

    syllabus_file_id = d.get("syllabus_file_id")
    replace_existing = d.get("replace", True)

    with closing(get_connection()) as con, con:
        if syllabus_file_id:
            con.execute(
                "UPDATE syllabus_files SET roadmap_id=? WHERE id=?",
                (rid, int(syllabus_file_id)),
            )
        if replace_existing:
            con.execute("DELETE FROM study_subjects WHERE roadmap_id=?", (rid,))

        saved_topics = 0
        for s_idx, subj in enumerate(subjects_payload):
            s_name = (subj.get("subject_name") or "").strip()
            if not s_name:
                continue
            cur = con.execute(
                "INSERT INTO study_subjects(roadmap_id, subject_name, description, display_order) VALUES (?, ?, ?, ?)",
                (rid, s_name, (subj.get("description") or "").strip(), s_idx),
            )
            sid = cur.lastrowid
            for t_idx, topic in enumerate(subj.get("topics") or []):
                t_name = (topic.get("topic_name") or "").strip()
                if not t_name:
                    continue
                con.execute(
                    """INSERT INTO study_topics
                       (subject_id, chapter_name, topic_name, subtopics, description,
                        estimated_minutes, priority, display_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        sid,
                        (topic.get("chapter_name") or "").strip(),
                        t_name,
                        (topic.get("subtopics") or "").strip(),
                        (topic.get("description") or "").strip(),
                        max(15, int(topic.get("estimated_minutes") or 60)),
                        (topic.get("priority") or "medium").lower(),
                        t_idx,
                    ),
                )
                saved_topics += 1

    return jsonify(ok=True, saved_topics=saved_topics, subjects=_get_subjects_with_topics(rid))


# -------------------- Subjects & Topics --------------------


def _get_subjects_with_topics(rid: int):
    subjects = run(
        "SELECT * FROM study_subjects WHERE roadmap_id=? ORDER BY display_order ASC, id ASC",
        (rid,),
    )[0]
    topics = run(
        """SELECT t.*, s.subject_name,
                  (SELECT dt.scheduled_date FROM daily_study_tasks dt WHERE dt.topic_id = t.id ORDER BY dt.scheduled_date ASC LIMIT 1) AS scheduled_date,
                  (SELECT dt.status FROM daily_study_tasks dt WHERE dt.topic_id = t.id ORDER BY dt.id DESC LIMIT 1) AS completion_status,
                  (SELECT COUNT(*) FROM topic_revisions tr WHERE tr.topic_id = t.id AND tr.status = 'completed') AS completed_revisions,
                  (SELECT COUNT(*) FROM topic_revisions tr WHERE tr.topic_id = t.id) AS total_revisions,
                  (SELECT COUNT(*) FROM roadmap_notes rn JOIN notes n ON n.id = rn.note_id WHERE rn.topic_id = t.id AND n.deleted_at IS NULL) AS notes_count
           FROM study_topics t
           JOIN study_subjects s ON s.id = t.subject_id
           WHERE s.roadmap_id=?
           ORDER BY s.display_order ASC, t.display_order ASC, t.id ASC""",
        (rid,),
    )[0]
    by_subj = {}
    for t in topics:
        by_subj.setdefault(t["subject_id"], []).append(t)
    for s in subjects:
        s["topics"] = by_subj.get(s["id"], [])
    return subjects


@roadmap_bp.get("/api/roadmaps/<int:rid>/subjects")
def list_subjects(rid):
    return jsonify(_get_subjects_with_topics(rid))


@roadmap_bp.post("/api/roadmaps/<int:rid>/subjects")
def create_subject(rid):
    d = request.get_json() or {}
    name = (d.get("subject_name") or "").strip()
    if not name:
        return jsonify(error="subject_name is required"), 400
    max_ord = run("SELECT COALESCE(MAX(display_order), -1) AS m FROM study_subjects WHERE roadmap_id=?", (rid,))[0][0]["m"]
    _, sid = run(
        "INSERT INTO study_subjects(roadmap_id, subject_name, description, display_order) VALUES (?, ?, ?, ?)",
        (rid, name, (d.get("description") or "").strip(), max_ord + 1),
    )
    return jsonify(run("SELECT * FROM study_subjects WHERE id=?", (sid,))[0][0]), 201


@roadmap_bp.put("/api/subjects/<int:sid>")
def update_subject(sid):
    d = request.get_json() or {}
    name = (d.get("subject_name") or "").strip()
    if not name:
        return jsonify(error="subject_name is required"), 400
    run(
        "UPDATE study_subjects SET subject_name=?, description=? WHERE id=?",
        (name, (d.get("description") or "").strip(), sid),
    )
    return jsonify(ok=True)


@roadmap_bp.delete("/api/subjects/<int:sid>")
def delete_subject(sid):
    run("DELETE FROM study_subjects WHERE id=?", (sid,))
    return jsonify(ok=True)


@roadmap_bp.get("/api/roadmaps/<int:rid>/topics")
def list_topics(rid):
    q = (request.args.get("q") or "").strip().lower()
    subject_id = request.args.get("subject_id")
    status_filter = (request.args.get("status") or "").strip().lower()
    sort_by = request.args.get("sort") or "order"

    topics = run(
        """SELECT t.*, s.subject_name, s.roadmap_id,
                  (SELECT dt.id FROM daily_study_tasks dt WHERE dt.topic_id = t.id ORDER BY dt.id DESC LIMIT 1) AS task_id,
                  (SELECT dt.scheduled_date FROM daily_study_tasks dt WHERE dt.topic_id = t.id ORDER BY dt.id DESC LIMIT 1) AS scheduled_date,
                  (SELECT dt.status FROM daily_study_tasks dt WHERE dt.topic_id = t.id ORDER BY dt.id DESC LIMIT 1) AS completion_status,
                  (SELECT COUNT(*) FROM topic_revisions tr WHERE tr.topic_id = t.id AND tr.status = 'completed') AS completed_revisions,
                  (SELECT COUNT(*) FROM topic_revisions tr WHERE tr.topic_id = t.id) AS total_revisions,
                  (SELECT COUNT(*) FROM roadmap_notes rn JOIN notes n ON n.id = rn.note_id WHERE rn.topic_id = t.id AND n.deleted_at IS NULL) AS notes_count
           FROM study_topics t
           JOIN study_subjects s ON s.id = t.subject_id
           WHERE s.roadmap_id=?
           ORDER BY s.display_order ASC, t.display_order ASC, t.id ASC""",
        (rid,),
    )[0]

    today = _today_iso()
    filtered = []
    for t in topics:
        st = t["completion_status"] or "unscheduled"
        if st in ("pending", "in_progress") and t["scheduled_date"] and t["scheduled_date"] < today:
            t["is_overdue"] = True
        else:
            t["is_overdue"] = False

        if subject_id and str(t["subject_id"]) != str(subject_id):
            continue
        if status_filter:
            if status_filter == "overdue":
                if not t["is_overdue"]:
                    continue
            elif st != status_filter:
                continue
        if q:
            hay = f"{t['subject_name']} {t['chapter_name']} {t['topic_name']} {t['subtopics']} {t['description']}".lower()
            if q not in hay:
                continue
        filtered.append(t)

    if sort_by == "date":
        filtered.sort(key=lambda x: (x["scheduled_date"] or "9999-99-99", x["id"]))
    elif sort_by == "priority":
        pr = {"high": 0, "medium": 1, "low": 2}
        filtered.sort(key=lambda x: (pr.get(x["priority"], 1), x["id"]))

    return jsonify(filtered)


@roadmap_bp.post("/api/roadmaps/<int:rid>/topics")
def create_topic(rid):
    d = request.get_json() or {}
    subject_id = d.get("subject_id")
    topic_name = (d.get("topic_name") or "").strip()
    if not subject_id or not topic_name:
        return jsonify(error="subject_id and topic_name are required"), 400

    subj = run("SELECT id FROM study_subjects WHERE id=? AND roadmap_id=?", (subject_id, rid))[0]
    if not subj:
        return jsonify(error="Subject not found in roadmap"), 404

    max_ord = run("SELECT COALESCE(MAX(display_order), -1) AS m FROM study_topics WHERE subject_id=?", (subject_id,))[0][0]["m"]
    _, tid = run(
        """INSERT INTO study_topics
           (subject_id, chapter_name, topic_name, subtopics, description, estimated_minutes, priority, display_order)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            subject_id,
            (d.get("chapter_name") or "").strip(),
            topic_name,
            (d.get("subtopics") or "").strip(),
            (d.get("description") or "").strip(),
            max(15, int(d.get("estimated_minutes") or 60)),
            (d.get("priority") or "medium").lower(),
            max_ord + 1,
        ),
    )

    if d.get("scheduled_date"):
        run(
            """INSERT INTO daily_study_tasks
               (roadmap_id, topic_id, task_type, title, description, scheduled_date, planned_minutes, status)
               VALUES (?, ?, 'study', ?, ?, ?, ?, 'pending')""",
            (
                rid,
                tid,
                topic_name,
                (d.get("subtopics") or d.get("description") or "").strip(),
                d["scheduled_date"],
                max(15, int(d.get("estimated_minutes") or 60)),
            ),
        )

    return jsonify(run("SELECT * FROM study_topics WHERE id=?", (tid,))[0][0]), 201


@roadmap_bp.put("/api/topics/<int:tid>")
def update_topic(tid):
    existing = run("SELECT * FROM study_topics WHERE id=?", (tid,))[0]
    if not existing:
        return jsonify(error="Topic not found"), 404
    cur = existing[0]
    d = request.get_json() or {}
    topic_name = (d.get("topic_name") or cur["topic_name"]).strip()
    est_mins = max(15, int(d.get("estimated_minutes", cur["estimated_minutes"])))
    run(
        """UPDATE study_topics
           SET subject_id=?, chapter_name=?, topic_name=?, subtopics=?, description=?,
               estimated_minutes=?, priority=?, updated_at=CURRENT_TIMESTAMP
           WHERE id=?""",
        (
            d.get("subject_id", cur["subject_id"]),
            d.get("chapter_name", cur["chapter_name"]),
            topic_name,
            d.get("subtopics", cur["subtopics"]),
            d.get("description", cur["description"]),
            est_mins,
            (d.get("priority") or cur["priority"]).lower(),
            tid,
        ),
    )
    if d.get("scheduled_date"):
        tasks = run("SELECT id FROM daily_study_tasks WHERE topic_id=? ORDER BY id DESC LIMIT 1", (tid,))[0]
        if tasks:
            run(
                "UPDATE daily_study_tasks SET scheduled_date=?, title=?, planned_minutes=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (d["scheduled_date"], topic_name, est_mins, tasks[0]["id"]),
            )
    else:
        run(
            "UPDATE daily_study_tasks SET title=?, planned_minutes=?, updated_at=CURRENT_TIMESTAMP WHERE topic_id=?",
            (topic_name, est_mins, tid),
        )
    return jsonify(ok=True)


@roadmap_bp.delete("/api/topics/<int:tid>")
def delete_topic(tid):
    run("DELETE FROM study_topics WHERE id=?", (tid,))
    return jsonify(ok=True)


@roadmap_bp.post("/api/roadmaps/<int:rid>/reorder")
def reorder_items(rid):
    d = request.get_json() or {}
    with closing(get_connection()) as con, con:
        for idx, sid in enumerate(d.get("subject_ids") or []):
            con.execute(
                "UPDATE study_subjects SET display_order=? WHERE id=? AND roadmap_id=?",
                (idx, int(sid), rid),
            )
        for idx, tid in enumerate(d.get("topic_ids") or []):
            con.execute(
                "UPDATE study_topics SET display_order=? WHERE id=?",
                (idx, int(tid)),
            )
    return jsonify(ok=True)


# -------------------- Roadmap Generator & Daily Tasks --------------------


@roadmap_bp.post("/api/roadmaps/<int:rid>/generate")
def generate_roadmap_schedule(rid):
    rm_rows = run("SELECT * FROM study_roadmaps WHERE id=?", (rid,))[0]
    if not rm_rows:
        return jsonify(error="Roadmap not found"), 404
    rm = rm_rows[0]
    d = request.get_json() or {}

    start_date = d.get("start_date") or rm["start_date"]
    end_date = d.get("end_date") or rm["end_date"]
    daily_mins = max(30, int(d.get("daily_study_minutes") or rm["daily_study_minutes"]))
    weekly_days_str = str(d.get("weekly_study_days") or rm["weekly_study_days"])
    weekly_days = [int(x) for x in weekly_days_str.split(",") if x.strip().isdigit()]
    weekly_test_day = d.get("weekly_test_day", rm["weekly_test_day"])
    include_daily_revision = d.get("include_daily_revision", True)
    include_weekly_test = d.get("include_weekly_test", True)

    topics = run(
        """SELECT t.*, s.display_order AS subject_order
           FROM study_topics t
           JOIN study_subjects s ON s.id = t.subject_id
           WHERE s.roadmap_id=?
           ORDER BY s.display_order ASC, t.display_order ASC, t.id ASC""",
        (rid,),
    )[0]

    if not topics:
        return jsonify(error="Add at least one subject and topic before generating a roadmap."), 400

    try:
        tasks, warnings, summary = generate_schedule_plan(
            topics=topics,
            start_date_str=start_date,
            end_date_str=end_date,
            daily_study_minutes=daily_mins,
            weekly_study_days=weekly_days,
            weekly_test_day=weekly_test_day,
            include_daily_revision=include_daily_revision,
            include_weekly_test=include_weekly_test,
        )
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    with closing(get_connection()) as con, con:
        con.execute(
            """UPDATE study_roadmaps
               SET start_date=?, end_date=?, daily_study_minutes=?, weekly_study_days=?,
                   weekly_test_day=?, updated_at=CURRENT_TIMESTAMP
               WHERE id=?""",
            (start_date, end_date, daily_mins, weekly_days_str, weekly_test_day, rid),
        )
        # Replace pending/unstarted tasks cleanly while preserving completed history if requested
        if d.get("replace", True):
            con.execute("DELETE FROM daily_study_tasks WHERE roadmap_id=?", (rid,))
        else:
            con.execute(
                "DELETE FROM daily_study_tasks WHERE roadmap_id=? AND status='pending'",
                (rid,),
            )

        for t in tasks:
            con.execute(
                """INSERT INTO daily_study_tasks
                   (roadmap_id, topic_id, task_type, title, description, scheduled_date, planned_minutes, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    rid,
                    t["topic_id"],
                    t["task_type"],
                    t["title"],
                    t["description"],
                    t["scheduled_date"],
                    t["planned_minutes"],
                    t["status"],
                ),
            )

    return jsonify(ok=True, warnings=warnings, summary=summary)


@roadmap_bp.get("/api/roadmaps/<int:rid>/daily")
def get_daily_plan(rid):
    target_date = request.args.get("date") or _today_iso()
    tasks = run(
        """SELECT dt.*, t.chapter_name, t.subtopics, t.priority, t.subject_id, s.subject_name,
                  (SELECT COUNT(*) FROM roadmap_notes rn JOIN notes n ON n.id = rn.note_id WHERE rn.topic_id = dt.topic_id AND n.deleted_at IS NULL) AS notes_count
           FROM daily_study_tasks dt
           LEFT JOIN study_topics t ON t.id = dt.topic_id
           LEFT JOIN study_subjects s ON s.id = t.subject_id
           WHERE dt.roadmap_id=? AND dt.scheduled_date=?
           ORDER BY
             CASE dt.task_type WHEN 'study' THEN 0 WHEN 'revision' THEN 1 ELSE 2 END,
             dt.id ASC""",
        (rid, target_date),
    )[0]

    revisions = run(
        """SELECT tr.*, t.topic_name, s.subject_name
           FROM topic_revisions tr
           JOIN study_topics t ON t.id = tr.topic_id
           JOIN study_subjects s ON s.id = t.subject_id
           WHERE tr.roadmap_id=? AND tr.scheduled_date=?
           ORDER BY tr.revision_number ASC""",
        (rid, target_date),
    )[0]

    overdue_tasks = run(
        """SELECT dt.*, s.subject_name
           FROM daily_study_tasks dt
           LEFT JOIN study_topics t ON t.id = dt.topic_id
           LEFT JOIN study_subjects s ON s.id = t.subject_id
           WHERE dt.roadmap_id=? AND dt.scheduled_date < ? AND dt.status IN ('pending', 'in_progress')
           ORDER BY dt.scheduled_date ASC""",
        (rid, target_date),
    )[0]

    total = len(tasks)
    completed = sum(1 for t in tasks if t["status"] == "completed")
    return jsonify(
        date=target_date,
        tasks=tasks,
        revisions=revisions,
        overdue_tasks=overdue_tasks,
        summary={
            "total": total,
            "completed": completed,
            "completion_pct": round((completed / total) * 100, 1) if total else 0,
            "planned_minutes": sum(t["planned_minutes"] for t in tasks),
            "actual_minutes": sum(t["actual_minutes"] for t in tasks),
        },
    )


@roadmap_bp.get("/api/roadmaps/<int:rid>/calendar")
def get_calendar_data(rid):
    start_d = request.args.get("start") or "2000-01-01"
    end_d = request.args.get("end") or "2099-12-31"
    tasks = run(
        """SELECT dt.*, s.subject_name, t.priority
           FROM daily_study_tasks dt
           LEFT JOIN study_topics t ON t.id = dt.topic_id
           LEFT JOIN study_subjects s ON s.id = t.subject_id
           WHERE dt.roadmap_id=? AND dt.scheduled_date BETWEEN ? AND ?
           ORDER BY dt.scheduled_date ASC, dt.id ASC""",
        (rid, start_d, end_d),
    )[0]
    revisions = run(
        """SELECT tr.*, t.topic_name, s.subject_name
           FROM topic_revisions tr
           JOIN study_topics t ON t.id = tr.topic_id
           JOIN study_subjects s ON s.id = t.subject_id
           WHERE tr.roadmap_id=? AND tr.scheduled_date BETWEEN ? AND ?
           ORDER BY tr.scheduled_date ASC""",
        (rid, start_d, end_d),
    )[0]
    tests = run(
        """SELECT mt.*, s.subject_name
           FROM mock_tests mt
           LEFT JOIN study_subjects s ON s.id = mt.subject_id
           WHERE mt.roadmap_id=? AND mt.test_date BETWEEN ? AND ?
           ORDER BY mt.test_date ASC""",
        (rid, start_d, end_d),
    )[0]
    return jsonify(tasks=tasks, revisions=revisions, tests=tests)


@roadmap_bp.post("/api/tasks")
def create_task():
    d = request.get_json() or {}
    rid = d.get("roadmap_id")
    title = (d.get("title") or "").strip()
    scheduled_date = (d.get("scheduled_date") or "").strip()
    if not rid or not title or not scheduled_date:
        return jsonify(error="roadmap_id, title, and scheduled_date are required"), 400
    _, tid = run(
        """INSERT INTO daily_study_tasks
           (roadmap_id, topic_id, task_type, title, description, scheduled_date, planned_minutes, status)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')""",
        (
            rid,
            d.get("topic_id"),
            d.get("task_type") or "custom",
            title,
            (d.get("description") or "").strip(),
            scheduled_date,
            max(10, int(d.get("planned_minutes") or 45)),
        ),
    )
    return jsonify(run("SELECT * FROM daily_study_tasks WHERE id=?", (tid,))[0][0]), 201


@roadmap_bp.put("/api/tasks/<int:task_id>")
def update_task(task_id):
    existing = run("SELECT * FROM daily_study_tasks WHERE id=?", (task_id,))[0]
    if not existing:
        return jsonify(error="Task not found"), 404
    cur = existing[0]
    d = request.get_json() or {}
    run(
        """UPDATE daily_study_tasks
           SET title=?, description=?, scheduled_date=?, planned_minutes=?, actual_minutes=?,
               updated_at=CURRENT_TIMESTAMP
           WHERE id=?""",
        (
            (d.get("title") or cur["title"]).strip(),
            d.get("description", cur["description"]),
            d.get("scheduled_date", cur["scheduled_date"]),
            max(5, int(d.get("planned_minutes", cur["planned_minutes"]))),
            max(0, int(d.get("actual_minutes", cur["actual_minutes"]))),
            task_id,
        ),
    )
    return jsonify(ok=True)


@roadmap_bp.patch("/api/tasks/<int:task_id>/status")
def update_task_status(task_id):
    d = request.get_json() or {}
    status = (d.get("status") or "").strip().lower()
    if status not in VALID_TASK_STATUSES:
        return jsonify(error="Invalid status"), 400

    with closing(get_connection()) as con, con:
        row = con.execute("SELECT * FROM daily_study_tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            return jsonify(error="Task not found"), 404

        now_iso = datetime.now().isoformat(timespec="seconds")
        started_at = row["started_at"]
        completed_at = row["completed_at"]
        if status == "in_progress" and not started_at:
            started_at = now_iso
        elif status == "completed":
            if not started_at:
                started_at = now_iso
            completed_at = now_iso
        elif status == "pending":
            completed_at = None

        con.execute(
            """UPDATE daily_study_tasks
               SET status=?, started_at=?, completed_at=?, updated_at=CURRENT_TIMESTAMP
               WHERE id=?""",
            (status, started_at, completed_at, task_id),
        )

        # Auto-generate spaced repetition revisions when a topic task is completed
        if status == "completed" and row["topic_id"]:
            base_date = (d.get("completed_date") or _today_iso())
            _create_revisions_for_topic(con, row["roadmap_id"], row["topic_id"], base_date)

    return jsonify(ok=True, status=status)


@roadmap_bp.post("/api/tasks/<int:task_id>/reschedule")
def reschedule_task(task_id):
    d = request.get_json() or {}
    new_date = (d.get("scheduled_date") or "").strip()
    if not new_date:
        return jsonify(error="scheduled_date is required"), 400
    try:
        parse_iso_date(new_date)
    except ValueError:
        return jsonify(error="Invalid date format"), 400

    run(
        "UPDATE daily_study_tasks SET scheduled_date=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
        (new_date, task_id),
    )
    return jsonify(ok=True)


@roadmap_bp.post("/api/tasks/<int:task_id>/sessions")
def log_study_session(task_id):
    d = request.get_json() or {}
    duration = max(1, round(float(d.get("duration_minutes") or 0), 1))
    now_iso = datetime.now().isoformat(timespec="seconds")
    with closing(get_connection()) as con, con:
        task = con.execute("SELECT id, actual_minutes FROM daily_study_tasks WHERE id=?", (task_id,)).fetchone()
        if not task:
            return jsonify(error="Task not found"), 404
        con.execute(
            "INSERT INTO study_sessions(task_id, start_time, end_time, duration_minutes) VALUES (?, ?, ?, ?)",
            (task_id, d.get("start_time") or now_iso, d.get("end_time") or now_iso, duration),
        )
        new_actual = round((task["actual_minutes"] or 0) + duration)
        con.execute(
            "UPDATE daily_study_tasks SET actual_minutes=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (new_actual, task_id),
        )
    return jsonify(ok=True, actual_minutes=new_actual)


# -------------------- Revisions --------------------


@roadmap_bp.get("/api/roadmaps/<int:rid>/revisions")
def list_revisions(rid):
    rows = run(
        """SELECT tr.*, t.topic_name, t.chapter_name, s.subject_name
           FROM topic_revisions tr
           JOIN study_topics t ON t.id = tr.topic_id
           JOIN study_subjects s ON s.id = t.subject_id
           WHERE tr.roadmap_id=?
           ORDER BY tr.scheduled_date ASC, tr.revision_number ASC""",
        (rid,),
    )[0]
    today = _today_iso()
    for r in rows:
        r["is_overdue"] = r["status"] == "pending" and r["scheduled_date"] < today
    return jsonify(rows)


@roadmap_bp.post("/api/revisions")
def create_revision():
    d = request.get_json() or {}
    topic_id = d.get("topic_id")
    roadmap_id = d.get("roadmap_id")
    scheduled_date = (d.get("scheduled_date") or "").strip()
    if not topic_id or not roadmap_id or not scheduled_date:
        return jsonify(error="topic_id, roadmap_id, and scheduled_date are required"), 400
    max_num = run("SELECT COALESCE(MAX(revision_number), 0) AS m FROM topic_revisions WHERE topic_id=?", (topic_id,))[0][0]["m"]
    _, rev_id = run(
        """INSERT INTO topic_revisions(topic_id, roadmap_id, revision_number, scheduled_date, status)
           VALUES (?, ?, ?, ?, 'pending')""",
        (topic_id, roadmap_id, max_num + 1, scheduled_date),
    )
    return jsonify(run("SELECT * FROM topic_revisions WHERE id=?", (rev_id,))[0][0]), 201


@roadmap_bp.patch("/api/revisions/<int:rev_id>/status")
def update_revision_status(rev_id):
    d = request.get_json() or {}
    status = (d.get("status") or "").strip().lower()
    if status not in VALID_REV_STATUSES:
        return jsonify(error="Invalid status"), 400
    completed_at = datetime.now().isoformat(timespec="seconds") if status == "completed" else None
    run(
        "UPDATE topic_revisions SET status=?, completed_at=? WHERE id=?",
        (status, completed_at, rev_id),
    )
    return jsonify(ok=True)


@roadmap_bp.post("/api/revisions/<int:rev_id>/reschedule")
def reschedule_revision(rev_id):
    d = request.get_json() or {}
    new_date = (d.get("scheduled_date") or "").strip()
    if not new_date:
        return jsonify(error="scheduled_date is required"), 400
    run("UPDATE topic_revisions SET scheduled_date=? WHERE id=?", (new_date, rev_id))
    return jsonify(ok=True)


# -------------------- Mock Tests --------------------


@roadmap_bp.get("/api/roadmaps/<int:rid>/tests")
def list_tests(rid):
    rows = run(
        """SELECT mt.*, s.subject_name
           FROM mock_tests mt
           LEFT JOIN study_subjects s ON s.id = mt.subject_id
           WHERE mt.roadmap_id=?
           ORDER BY mt.test_date DESC, mt.id DESC""",
        (rid,),
    )[0]
    return jsonify(rows)


@roadmap_bp.post("/api/roadmaps/<int:rid>/tests")
@roadmap_bp.post("/api/tests")
def create_test(rid=None):
    d = request.get_json() or {}
    roadmap_id = rid or d.get("roadmap_id")
    test_name = (d.get("test_name") or "").strip()
    test_date = (d.get("test_date") or _today_iso()).strip()
    if not roadmap_id or not test_name:
        return jsonify(error="roadmap_id and test_name are required"), 400

    total = max(1.0, float(d.get("total_marks") or 100))
    obtained = d.get("obtained_marks")
    pct = None
    if obtained is not None and str(obtained) != "":
        obtained = float(obtained)
        pct = round((obtained / total) * 100, 2)
    else:
        obtained = None

    _, tid = run(
        """INSERT INTO mock_tests
           (roadmap_id, subject_id, test_name, test_type, test_date, total_marks, obtained_marks, percentage, remarks)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            roadmap_id,
            d.get("subject_id") or None,
            test_name,
            d.get("test_type") or "weekly",
            test_date,
            total,
            obtained,
            pct,
            (d.get("remarks") or "").strip(),
        ),
    )
    return jsonify(run("SELECT * FROM mock_tests WHERE id=?", (tid,))[0][0]), 201


@roadmap_bp.put("/api/tests/<int:test_id>")
def update_test(test_id):
    existing = run("SELECT * FROM mock_tests WHERE id=?", (test_id,))[0]
    if not existing:
        return jsonify(error="Test not found"), 404
    cur = existing[0]
    d = request.get_json() or {}
    total = max(1.0, float(d.get("total_marks", cur["total_marks"])))
    obtained = d.get("obtained_marks", cur["obtained_marks"])
    pct = None
    if obtained is not None and str(obtained) != "":
        obtained = float(obtained)
        pct = round((obtained / total) * 100, 2)
    else:
        obtained = None

    run(
        """UPDATE mock_tests
           SET subject_id=?, test_name=?, test_type=?, test_date=?,
               total_marks=?, obtained_marks=?, percentage=?, remarks=?
           WHERE id=?""",
        (
            d.get("subject_id", cur["subject_id"]),
            (d.get("test_name") or cur["test_name"]).strip(),
            d.get("test_type", cur["test_type"]),
            d.get("test_date", cur["test_date"]),
            total,
            obtained,
            pct,
            d.get("remarks", cur["remarks"]),
            test_id,
        ),
    )
    return jsonify(ok=True)


@roadmap_bp.delete("/api/tests/<int:test_id>")
def delete_test(test_id):
    run("DELETE FROM mock_tests WHERE id=?", (test_id,))
    return jsonify(ok=True)


# -------------------- Analytics & Reminders --------------------


@roadmap_bp.get("/api/roadmaps/<int:rid>/analytics")
def get_analytics(rid):
    today = _today_iso()
    subjects = run(
        "SELECT id, subject_name FROM study_subjects WHERE roadmap_id=? ORDER BY display_order ASC, id ASC",
        (rid,),
    )[0]
    topics = run(
        """SELECT t.id, t.subject_id,
                  (SELECT dt.status FROM daily_study_tasks dt WHERE dt.topic_id = t.id ORDER BY dt.id DESC LIMIT 1) AS status,
                  (SELECT dt.scheduled_date FROM daily_study_tasks dt WHERE dt.topic_id = t.id ORDER BY dt.id DESC LIMIT 1) AS scheduled_date
           FROM study_topics t
           JOIN study_subjects s ON s.id = t.subject_id
           WHERE s.roadmap_id=?""",
        (rid,),
    )[0]

    total_topics = len(topics)
    completed_topics = sum(1 for t in topics if t["status"] == "completed")
    in_progress_topics = sum(1 for t in topics if t["status"] == "in_progress")
    overdue_topics = sum(
        1
        for t in topics
        if t["status"] in ("pending", "in_progress") and t["scheduled_date"] and t["scheduled_date"] < today
    )
    pending_topics = total_topics - completed_topics

    subject_progress = []
    for s in subjects:
        s_topics = [t for t in topics if t["subject_id"] == s["id"]]
        s_total = len(s_topics)
        s_done = sum(1 for t in s_topics if t["status"] == "completed")
        subject_progress.append(
            {
                "subject_id": s["id"],
                "subject_name": s["subject_name"],
                "total": s_total,
                "completed": s_done,
                "percentage": round((s_done / s_total) * 100, 1) if s_total else 0,
            }
        )

    rev_rows = run("SELECT status, scheduled_date FROM topic_revisions WHERE roadmap_id=?", (rid,))[0]
    completed_revisions = sum(1 for r in rev_rows if r["status"] == "completed")
    upcoming_revisions = sum(1 for r in rev_rows if r["status"] == "pending" and r["scheduled_date"] >= today)
    overdue_revisions = sum(1 for r in rev_rows if r["status"] == "pending" and r["scheduled_date"] < today)

    time_stats = run(
        """SELECT COALESCE(SUM(actual_minutes), 0) AS total_actual,
                  COUNT(DISTINCT CASE WHEN actual_minutes > 0 THEN scheduled_date END) AS active_days
           FROM daily_study_tasks WHERE roadmap_id=?""",
        (rid,),
    )[0][0]
    total_study_hours = round((time_stats["total_actual"] or 0) / 60, 2)
    avg_daily_minutes = round((time_stats["total_actual"] or 0) / max(1, time_stats["active_days"] or 1), 1)

    # Weekly completion (last 7 days including today)
    week_start = (date.today() - timedelta(days=6)).isoformat()
    week_tasks = run(
        "SELECT status FROM daily_study_tasks WHERE roadmap_id=? AND scheduled_date BETWEEN ? AND ?",
        (rid, week_start, today),
    )[0]
    week_total = len(week_tasks)
    week_done = sum(1 for t in week_tasks if t["status"] == "completed")

    # Tests & weak subjects
    tests = run(
        """SELECT mt.*, s.subject_name
           FROM mock_tests mt
           LEFT JOIN study_subjects s ON s.id = mt.subject_id
           WHERE mt.roadmap_id=? AND mt.percentage IS NOT NULL
           ORDER BY mt.test_date ASC, mt.id ASC""",
        (rid,),
    )[0]
    improvement_pct = 0
    if len(tests) >= 2:
        improvement_pct = round(tests[-1]["percentage"] - tests[0]["percentage"], 1)

    weak_subjects = [
        sp for sp in subject_progress if sp["total"] > 0 and sp["percentage"] < 50
    ]

    return jsonify(
        total_subjects=len(subjects),
        total_topics=total_topics,
        completed_topics=completed_topics,
        pending_topics=pending_topics,
        in_progress_topics=in_progress_topics,
        overdue_topics=overdue_topics,
        overall_percentage=round((completed_topics / total_topics) * 100, 1) if total_topics else 0,
        completed_revisions=completed_revisions,
        upcoming_revisions=upcoming_revisions,
        overdue_revisions=overdue_revisions,
        total_study_hours=total_study_hours,
        avg_daily_minutes=avg_daily_minutes,
        weekly_completion_pct=round((week_done / week_total) * 100, 1) if week_total else 0,
        subject_progress=subject_progress,
        weak_subjects=weak_subjects,
        test_history=tests,
        improvement_pct=improvement_pct,
    )


@roadmap_bp.get("/api/roadmaps/<int:rid>/reminders")
def get_reminders(rid):
    today = request.args.get("date") or _today_iso()
    rm = run("SELECT name, end_date FROM study_roadmaps WHERE id=?", (rid,))[0]
    pending_today = run(
        "SELECT COUNT(*) AS c FROM daily_study_tasks WHERE roadmap_id=? AND scheduled_date=? AND status IN ('pending','in_progress')",
        (rid, today),
    )[0][0]["c"]
    overdue_tasks = run(
        "SELECT COUNT(*) AS c FROM daily_study_tasks WHERE roadmap_id=? AND scheduled_date < ? AND status IN ('pending','in_progress')",
        (rid, today),
    )[0][0]["c"]
    revisions_due = run(
        "SELECT COUNT(*) AS c FROM topic_revisions WHERE roadmap_id=? AND scheduled_date <= ? AND status='pending'",
        (rid, today),
    )[0][0]["c"]
    upcoming_tests = run(
        "SELECT test_name, test_date FROM mock_tests WHERE roadmap_id=? AND test_date >= ? AND obtained_marks IS NULL ORDER BY test_date ASC LIMIT 3",
        (rid, today),
    )[0]

    days_left = None
    if rm:
        days_left = (parse_iso_date(rm[0]["end_date"]) - parse_iso_date(today)).days

    return jsonify(
        pending_today=pending_today,
        overdue_tasks=overdue_tasks,
        revisions_due=revisions_due,
        upcoming_tests=upcoming_tests,
        days_left=days_left,
    )


# -------------------- NoteFlow Notes Integration --------------------


@roadmap_bp.get("/api/topics/<int:tid>/notes")
def get_topic_notes(tid):
    rows = run(
        """SELECT n.id, n.title, n.updated
           FROM roadmap_notes rn
           JOIN notes n ON n.id = rn.note_id
           WHERE rn.topic_id=? AND n.deleted_at IS NULL
           ORDER BY n.updated DESC, n.id DESC""",
        (tid,),
    )[0]
    return jsonify(rows)


@roadmap_bp.post("/api/topics/<int:tid>/notes")
def attach_or_create_topic_note(tid):
    topic_rows = run("SELECT id, topic_name FROM study_topics WHERE id=?", (tid,))[0]
    if not topic_rows:
        return jsonify(error="Topic not found"), 404
    d = request.get_json() or {}
    note_id = d.get("note_id")

    with closing(get_connection()) as con, con:
        if note_id:
            note = con.execute("SELECT id, title FROM notes WHERE id=? AND deleted_at IS NULL", (note_id,)).fetchone()
            if not note:
                return jsonify(error="Note not found"), 404
            nid = note["id"]
        else:
            title = (d.get("title") or topic_rows[0]["topic_name"]).strip()
            cur = con.execute(
                "INSERT INTO notes(title, content, plain) VALUES (?, ?, ?)",
                (title, "", ""),
            )
            nid = cur.lastrowid

        con.execute(
            "INSERT OR IGNORE INTO roadmap_notes(topic_id, note_id) VALUES (?, ?)",
            (tid, nid),
        )
    return jsonify(note_id=nid, topic_id=tid), 201


@roadmap_bp.delete("/api/topics/<int:tid>/notes/<int:nid>")
def unlink_topic_note(tid, nid):
    run("DELETE FROM roadmap_notes WHERE topic_id=? AND note_id=?", (tid, nid))
    return jsonify(ok=True)
