import uuid
from pathlib import Path
from flask import Flask, jsonify, request, render_template

from db import init_db, run
from roadmap_routes import roadmap_bp

app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True
UPLOAD_DIR = Path(__file__).with_name("static") / "uploads"
ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}

init_db()
app.register_blueprint(roadmap_bp)


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/notes")
def list_notes():
    q = f"%{request.args.get('q', '')}%"
    in_trash = request.args.get("trash") == "1"
    if in_trash:
        rows = run(
            "SELECT id,title,deleted_at FROM notes WHERE deleted_at IS NOT NULL "
            "AND (title LIKE ? OR plain LIKE ?) ORDER BY deleted_at DESC, id DESC",
            (q, q),
        )[0]
    else:
        rows = run(
            "SELECT id,title FROM notes WHERE deleted_at IS NULL "
            "AND (title LIKE ? OR plain LIKE ?) ORDER BY updated DESC, id DESC",
            (q, q),
        )[0]
    trash_count = run("SELECT COUNT(*) AS c FROM notes WHERE deleted_at IS NOT NULL")[0][0]["c"]
    resp = jsonify(rows)
    resp.headers["X-Trash-Count"] = str(trash_count)
    return resp


@app.post("/api/notes")
def new_note():
    data = request.get_json() or {}
    title = (data.get("title") or "New note").strip() or "New note"
    _, i = run("INSERT INTO notes(title,content,plain) VALUES(?,?,?)", (title, "", ""))
    return jsonify(id=i)


@app.get("/api/notes/<int:i>")
def get_note(i):
    rows = run("SELECT * FROM notes WHERE id=?", (i,))[0]
    return jsonify(rows[0]) if rows else ("", 404)


@app.put("/api/notes/<int:i>")
def save_note(i):
    d = request.get_json()
    run(
        "UPDATE notes SET title=?,content=?,plain=?,updated=CURRENT_TIMESTAMP WHERE id=?",
        (d["title"], d["content"], d["plain"], i),
    )
    return jsonify(ok=True)


@app.patch("/api/notes/<int:i>")
def rename_note(i):
    data = request.get_json() or {}
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify(error="A note name is required"), 400
    rows = run("SELECT id FROM notes WHERE id=?", (i,))[0]
    if not rows:
        return jsonify(error="Note not found"), 404
    run("UPDATE notes SET title=?,updated=CURRENT_TIMESTAMP WHERE id=?", (title, i))
    return jsonify(ok=True)


@app.delete("/api/notes/<int:i>")
def delete_note(i):
    if request.args.get("permanent") == "1":
        run("DELETE FROM notes WHERE id=?", (i,))
    else:
        run("UPDATE notes SET deleted_at=CURRENT_TIMESTAMP WHERE id=?", (i,))
    return jsonify(ok=True)


@app.post("/api/notes/<int:i>/restore")
def restore_note(i):
    run("UPDATE notes SET deleted_at=NULL, updated=CURRENT_TIMESTAMP WHERE id=?", (i,))
    return jsonify(ok=True)


@app.delete("/api/trash")
def empty_trash():
    run("DELETE FROM notes WHERE deleted_at IS NOT NULL")
    return jsonify(ok=True)


@app.post("/api/upload")
def upload_image():
    file = request.files.get("image")
    if not file or not file.filename:
        return jsonify(error="No image provided"), 400
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        return jsonify(error="Unsupported image type"), 400
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{ext}"
    file.save(UPLOAD_DIR / filename)
    return jsonify(url=f"/static/uploads/{filename}")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
