"""待办清单 — Flask + SQLite 全栈应用.

运行：
    pip install -r requirements.txt
    python app.py            # 默认 http://127.0.0.1:5000

数据保存在 data/todo.db（SQLite，标准库 sqlite3）。
"""
import json
import os
import sqlite3
from datetime import date, datetime, timedelta

from flask import Flask, g, jsonify, request, send_from_directory

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DEFAULT_DB = os.path.join(DATA_DIR, "todo.db")

CATEGORIES = ("work", "life", "other")
PRIORITIES = ("high", "medium", "low")
RECURRING = ("none", "daily", "weekly")


def create_app(db_path=None):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config["DATABASE"] = db_path or os.environ.get("TODO_DB") or DEFAULT_DB

    @app.before_request
    def _open_db():
        os.makedirs(DATA_DIR, exist_ok=True)
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        init_db(g.db)

    @app.teardown_appcontext
    def _close_db(exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    # ---------- 页面 ----------
    @app.route("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    # ---------- 任务 ----------
    @app.route("/api/tasks", methods=["GET"])
    def list_tasks():
        q = (request.args.get("q") or "").strip()
        status = request.args.get("status") or "all"  # all | active | done
        category = request.args.get("category") or ""
        priority = request.args.get("priority") or ""
        tag = (request.args.get("tag") or "").strip()
        sort = request.args.get("sort") or "created"
        order = request.args.get("order") or "desc"

        where, params = [], []
        if status == "active":
            where.append("t.done = 0")
        elif status == "done":
            where.append("t.done = 1")
        if category in CATEGORIES:
            where.append("t.category = ?")
            params.append(category)
        if priority in PRIORITIES:
            where.append("t.priority = ?")
            params.append(priority)
        if q:
            where.append("(t.title LIKE ? OR t.id IN (SELECT task_id FROM task_tags JOIN tags ON tags.id = task_tags.tag_id WHERE tags.name LIKE ?))")
            params += [f"%{q}%", f"%{q}%"]
        if tag:
            where.append("t.id IN (SELECT task_id FROM task_tags JOIN tags ON tags.id = task_tags.tag_id WHERE tags.name = ?)")
            params.append(tag)

        sort_sql = {
            "due": "t.due IS NULL, t.due",
            "priority": "CASE t.priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END",
            "created": "t.created_at",
            "title": "t.title COLLATE NOCASE",
        }.get(sort, "t.created_at")
        direction = "ASC" if order == "asc" else "DESC"
        # 截止日期按升序更合理；其它排序默认倒序
        if sort == "due":
            direction = "ASC"
        sql = ("SELECT t.* FROM tasks t"
               + (" WHERE " + " AND ".join(where) if where else "")
               + f" ORDER BY {sort_sql} {direction}, t.id DESC")
        rows = g.db.execute(sql, params).fetchall()
        return jsonify([task_to_dict(g.db, r) for r in rows])

    @app.route("/api/tasks", methods=["POST"])
    def create_task():
        data = request.get_json(silent=True) or {}
        title = (data.get("title") or "").strip()
        if not title:
            return jsonify({"error": "标题不能为空"}), 400
        category = data.get("category") or "other"
        priority = data.get("priority") or "medium"
        recurring = data.get("recurring") or "none"
        due = data.get("due") or None
        if category not in CATEGORIES:
            return jsonify({"error": "分类无效"}), 400
        if priority not in PRIORITIES:
            return jsonify({"error": "优先级无效"}), 400
        if recurring not in RECURRING:
            return jsonify({"error": "重复周期无效"}), 400
        if due and not _valid_date(due):
            return jsonify({"error": "截止日期格式应为 YYYY-MM-DD"}), 400
        now = datetime.now().isoformat(timespec="seconds")
        cur = g.db.execute(
            "INSERT INTO tasks (title, category, priority, due, done, recurring, created_at)"
            " VALUES (?, ?, ?, ?, 0, ?, ?)",
            (title, category, priority, due, recurring, now),
        )
        task_id = cur.lastrowid
        set_tags(g.db, task_id, data.get("tags") or [])
        for i, st in enumerate(data.get("subtasks") or []):
            if isinstance(st, dict):
                st = st.get("title", "")
            if str(st).strip():
                g.db.execute("INSERT INTO subtasks (task_id, title, done, position) VALUES (?, ?, 0, ?)",
                             (task_id, str(st).strip(), i))
        g.db.commit()
        return jsonify(task_to_dict(g.db, _get_task_or_404(g.db, task_id))), 201

    @app.route("/api/tasks/<int:task_id>", methods=["GET"])
    def get_task(task_id):
        return jsonify(task_to_dict(g.db, _get_task_or_404(g.db, task_id)))

    @app.route("/api/tasks/<int:task_id>", methods=["PUT"])
    def update_task(task_id):
        _get_task_or_404(g.db, task_id)
        data = request.get_json(silent=True) or {}
        fields, params = [], []
        for key, allowed in (("title", None), ("category", CATEGORIES),
                            ("priority", PRIORITIES), ("recurring", RECURRING)):
            if key in data:
                if allowed and data[key] not in allowed:
                    return jsonify({"error": f"{key} 无效"}), 400
                if key == "title" and not str(data[key]).strip():
                    return jsonify({"error": "标题不能为空"}), 400
                fields.append(f"{key} = ?")
                params.append(data[key].strip() if key == "title" else data[key])
        if "due" in data:
            if data["due"] and not _valid_date(data["due"]):
                return jsonify({"error": "截止日期格式应为 YYYY-MM-DD"}), 400
            fields.append("due = ?")
            params.append(data["due"] or None)
        if "done" in data:
            done = 1 if data["done"] else 0
            fields.append("done = ?")
            params.append(done)
            fields.append("completed_at = ?")
            params.append(datetime.now().isoformat(timespec="seconds") if done else None)
        if fields:
            g.db.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id = ?", params + [task_id])
        if "tags" in data:
            set_tags(g.db, task_id, data["tags"])
        g.db.commit()
        return jsonify(task_to_dict(g.db, _get_task_or_404(g.db, task_id)))

    @app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
    def delete_task(task_id):
        _get_task_or_404(g.db, task_id)
        g.db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        g.db.commit()
        return jsonify({"ok": True})

    @app.route("/api/tasks/<int:task_id>/toggle", methods=["POST"])
    def toggle_task(task_id):
        row = _get_task_or_404(g.db, task_id)
        done = 0 if row["done"] else 1
        now = datetime.now().isoformat(timespec="seconds")
        g.db.execute("UPDATE tasks SET done = ?, completed_at = ? WHERE id = ?",
                     (done, now if done else None, task_id))
        # 重复任务：完成后自动生成下一期
        if done and row["recurring"] in ("daily", "weekly") and row["due"]:
            delta = timedelta(days=1) if row["recurring"] == "daily" else timedelta(days=7)
            next_due = (date.fromisoformat(row["due"]) + delta).isoformat()
            g.db.execute(
                "INSERT INTO tasks (title, category, priority, due, done, recurring, created_at)"
                " VALUES (?, ?, ?, ?, 0, ?, ?)",
                (row["title"], row["category"], row["priority"], next_due, row["recurring"], now),
            )
        g.db.commit()
        return jsonify(task_to_dict(g.db, _get_task_or_404(g.db, task_id)))

    @app.route("/api/tasks/completed", methods=["DELETE"])
    def clear_completed():
        g.db.execute("DELETE FROM tasks WHERE done = 1")
        g.db.commit()
        return jsonify({"ok": True})

    # ---------- 子任务 ----------
    @app.route("/api/tasks/<int:task_id>/subtasks", methods=["POST"])
    def add_subtask(task_id):
        _get_task_or_404(g.db, task_id)
        data = request.get_json(silent=True) or {}
        title = (data.get("title") or "").strip()
        if not title:
            return jsonify({"error": "子任务标题不能为空"}), 400
        pos = g.db.execute("SELECT COALESCE(MAX(position), -1) + 1 AS p FROM subtasks WHERE task_id = ?",
                           (task_id,)).fetchone()["p"]
        cur = g.db.execute("INSERT INTO subtasks (task_id, title, done, position) VALUES (?, ?, 0, ?)",
                           (task_id, title, pos))
        g.db.commit()
        row = g.db.execute("SELECT * FROM subtasks WHERE id = ?", (cur.lastrowid,)).fetchone()
        return jsonify(dict(row)), 201

    @app.route("/api/subtasks/<int:sub_id>", methods=["PUT"])
    def update_subtask(sub_id):
        row = g.db.execute("SELECT * FROM subtasks WHERE id = ?", (sub_id,)).fetchone()
        if row is None:
            return jsonify({"error": "子任务不存在"}), 404
        data = request.get_json(silent=True) or {}
        if "done" in data:
            g.db.execute("UPDATE subtasks SET done = ? WHERE id = ?", (1 if data["done"] else 0, sub_id))
        if "title" in data and str(data["title"]).strip():
            g.db.execute("UPDATE subtasks SET title = ? WHERE id = ?", (str(data["title"]).strip(), sub_id))
        g.db.commit()
        return jsonify(dict(g.db.execute("SELECT * FROM subtasks WHERE id = ?", (sub_id,)).fetchone()))

    @app.route("/api/subtasks/<int:sub_id>", methods=["DELETE"])
    def delete_subtask(sub_id):
        if g.db.execute("SELECT * FROM subtasks WHERE id = ?", (sub_id,)).fetchone() is None:
            return jsonify({"error": "子任务不存在"}), 404
        g.db.execute("DELETE FROM subtasks WHERE id = ?", (sub_id,))
        g.db.commit()
        return jsonify({"ok": True})

    # ---------- 标签 / 统计 / 导入导出 ----------
    @app.route("/api/tags", methods=["GET"])
    def list_tags():
        rows = g.db.execute(
            "SELECT tags.name, COUNT(task_tags.task_id) AS count FROM tags"
            " LEFT JOIN task_tags ON task_tags.tag_id = tags.id"
            " GROUP BY tags.id ORDER BY count DESC, tags.name").fetchall()
        return jsonify([dict(r) for r in rows])

    @app.route("/api/stats", methods=["GET"])
    def stats():
        db = g.db
        total = db.execute("SELECT COUNT(*) c FROM tasks").fetchone()["c"]
        done = db.execute("SELECT COUNT(*) c FROM tasks WHERE done = 1").fetchone()["c"]
        overdue = db.execute("SELECT COUNT(*) c FROM tasks WHERE done = 0 AND due IS NOT NULL AND due < date('now')").fetchone()["c"]
        week_ago = (datetime.now() - timedelta(days=7)).isoformat(timespec="seconds")
        done_week = db.execute("SELECT COUNT(*) c FROM tasks WHERE done = 1 AND completed_at >= ?", (week_ago,)).fetchone()["c"]
        by_category = {r["category"]: r["c"] for r in db.execute("SELECT category, COUNT(*) c FROM tasks GROUP BY category")}
        by_priority = {r["priority"]: r["c"] for r in db.execute("SELECT priority, COUNT(*) c FROM tasks GROUP BY priority")}
        return jsonify({
            "total": total, "done": done, "active": total - done,
            "overdue": overdue, "done_this_week": done_week,
            "by_category": by_category, "by_priority": by_priority,
        })

    @app.route("/api/tasks/export", methods=["GET"])
    def export_tasks():
        rows = g.db.execute("SELECT * FROM tasks ORDER BY created_at").fetchall()
        return jsonify([task_to_dict(g.db, r) for r in rows])

    @app.route("/api/tasks/import", methods=["POST"])
    def import_tasks():
        data = request.get_json(silent=True)
        if not isinstance(data, list):
            return jsonify({"error": "导入数据应为任务数组"}), 400
        imported = 0
        for item in data:
            if not isinstance(item, dict) or not str(item.get("title") or "").strip():
                continue
            now = datetime.now().isoformat(timespec="seconds")
            cur = g.db.execute(
                "INSERT INTO tasks (title, category, priority, due, done, recurring, created_at, completed_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (str(item["title"]).strip(),
                 item.get("category") if item.get("category") in CATEGORIES else "other",
                 item.get("priority") if item.get("priority") in PRIORITIES else "medium",
                 item.get("due") if item.get("due") and _valid_date(item["due"]) else None,
                 1 if item.get("done") else 0,
                 item.get("recurring") if item.get("recurring") in RECURRING else "none",
                 item.get("created_at") or now,
                 item.get("completed_at")),
            )
            set_tags(g.db, cur.lastrowid, item.get("tags") or [])
            for i, st in enumerate(item.get("subtasks") or []):
                title = st.get("title") if isinstance(st, dict) else st
                if str(title or "").strip():
                    g.db.execute("INSERT INTO subtasks (task_id, title, done, position) VALUES (?, ?, ?, ?)",
                                 (cur.lastrowid, str(title).strip(), 1 if isinstance(st, dict) and st.get("done") else 0, i))
            imported += 1
        g.db.commit()
        return jsonify({"imported": imported}), 201

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return jsonify({"error": "不存在"}), 404
        return e

    return app


# ---------- 数据库 ----------
SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'other',
    priority TEXT NOT NULL DEFAULT 'medium',
    due TEXT,
    done INTEGER NOT NULL DEFAULT 0,
    recurring TEXT NOT NULL DEFAULT 'none',
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS subtasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS task_tags (
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, tag_id)
);
"""


def init_db(db):
    db.executescript(SCHEMA)
    db.commit()


def _valid_date(s):
    try:
        date.fromisoformat(s)
        return True
    except ValueError:
        return False


def _get_task_or_404(db, task_id):
    row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        from flask import abort
        abort(404, description="任务不存在")
    return row


def set_tags(db, task_id, tags):
    db.execute("DELETE FROM task_tags WHERE task_id = ?", (task_id,))
    for name in tags:
        name = str(name).strip()
        if not name:
            continue
        db.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
        tag_id = db.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()["id"]
        db.execute("INSERT OR IGNORE INTO task_tags (task_id, tag_id) VALUES (?, ?)", (task_id, tag_id))


def task_to_dict(db, row):
    d = dict(row)
    d["done"] = bool(d["done"])
    d["overdue"] = bool(d["due"] and not d["done"] and d["due"] < date.today().isoformat())
    d["tags"] = [r["name"] for r in db.execute(
        "SELECT tags.name FROM tags JOIN task_tags ON tags.id = task_tags.tag_id WHERE task_tags.task_id = ? ORDER BY tags.name",
        (d["id"],))]
    d["subtasks"] = [dict(r) for r in db.execute(
        "SELECT * FROM subtasks WHERE task_id = ? ORDER BY position, id", (d["id"],))]
    for st in d["subtasks"]:
        st["done"] = bool(st["done"])
    return d


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
