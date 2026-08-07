# -*- coding: utf-8 -*-
"""
نظام الأحوال — الخادم (Flask + SQLite)
تشغيل:  python app.py   ثم افتح  http://localhost:5000
"""
import secrets
import time
from functools import wraps

import os

from flask import Flask, g, jsonify, render_template, request, send_from_directory
from werkzeug.security import check_password_hash, generate_password_hash

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "uploads")
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MAX_PHOTO_MB = 5
MAX_PHOTOS = 4

import database

TOKEN_TTL = 12 * 60 * 60  # صلاحية الجلسة: 12 ساعة

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False
database.init_db()

# حساب المدير الافتراضي (يُنشأ مرة واحدة إن كانت القاعدة فارغة)
DEFAULT_ADMIN_USER = "admin123"
DEFAULT_ADMIN_PASS = "12345678"

def _seed_admin():
    conn = database.get_connection()
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        conn.execute(
            "INSERT INTO users (username, full_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
            (DEFAULT_ADMIN_USER, "مدير النظام",
             generate_password_hash(DEFAULT_ADMIN_PASS), "admin", int(time.time() * 1000)),
        )
        conn.commit()
    conn.close()

_seed_admin()


# ---------------------------------------------------------------- اتصال القاعدة
def db():
    if "db" not in g:
        g.db = database.get_connection()
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def now() -> int:
    return int(time.time() * 1000)


def audit(user_id, action, entity, entity_id=None):
    db().execute(
        "INSERT INTO audit_log (user_id, action, entity, entity_id, created_at) VALUES (?,?,?,?,?)",
        (user_id, action, entity, entity_id, now()),
    )


# ---------------------------------------------------------------- المصادقة
def current_session():
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth[7:].strip()
    row = db().execute(
        """SELECT s.token, s.secret_ok, s.expires_at,
                  u.id AS user_id, u.username, u.full_name, u.role,
                  u.secret_pin_hash IS NOT NULL AS has_pin
           FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token = ?""",
        (token,),
    ).fetchone()
    if not row or row["expires_at"] < now():
        return None
    return row


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        sess = current_session()
        if not sess:
            return jsonify(error="الجلسة منتهية — سجّل الدخول من جديد"), 401
        g.sess = sess
        return fn(*args, **kwargs)

    return wrapper


def secret_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if not g.sess["secret_ok"]:
            return jsonify(error="هذا القسم مقفل — أدخل الرمز أولًا"), 403
        return fn(*args, **kwargs)

    return wrapper


@app.post("/api/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    row = db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if not row or not check_password_hash(row["password_hash"], password):
        return jsonify(error="اسم المستخدم أو كلمة المرور غير صحيحة"), 401
    audit(row["id"], "login", "user", row["id"])
    return _issue_token(row["id"])


def _issue_token(user_id: int):
    conn = db()
    token = secrets.token_hex(32)
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?,?,?,?)",
        (token, user_id, now(), now() + TOKEN_TTL * 1000),
    )
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now(),))
    conn.commit()
    user = conn.execute(
        "SELECT id, username, full_name, role, secret_pin_hash IS NOT NULL AS has_pin FROM users WHERE id=?",
        (user_id,),
    ).fetchone()
    return jsonify(token=token, user=dict(user))


@app.post("/api/auth/logout")
@login_required
def logout():
    db().execute("DELETE FROM sessions WHERE token = ?", (g.sess["token"],))
    db().commit()
    return jsonify(ok=True)


@app.get("/api/auth/me")
@login_required
def me():
    s = g.sess
    return jsonify(
        user=dict(
            id=s["user_id"], username=s["username"], full_name=s["full_name"],
            role=s["role"], has_pin=bool(s["has_pin"]),
        ),
        secret_unlocked=bool(s["secret_ok"]),
    )



def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if g.sess["role"] != "admin":
            return jsonify(error="هذه الصلاحية للمدير فقط"), 403
        return fn(*args, **kwargs)

    return wrapper


# ---------------------------------------------------------------- إدارة المستخدمين (المدير)
@app.get("/api/admin/users")
@admin_required
def admin_list_users():
    rows = db().execute(
        """SELECT id, username, full_name, role, created_at,
                  (SELECT COUNT(*) FROM sessions s WHERE s.user_id = users.id AND s.expires_at > ?) AS active_sessions
           FROM users ORDER BY created_at""", (now(),)
    ).fetchall()
    return jsonify(items=[dict(r) for r in rows])


@app.post("/api/admin/users")
@admin_required
def admin_create_user():
    d = request.get_json(silent=True) or {}
    username = (d.get("username") or "").strip()
    full_name = (d.get("full_name") or "").strip()
    password = d.get("password") or ""
    role = d.get("role") if d.get("role") in ("admin", "officer") else "officer"
    if not username or not full_name or len(password) < 6:
        return jsonify(error="أكمل البيانات — كلمة المرور 6 أحرف على الأقل"), 400
    conn = db()
    try:
        cur = conn.execute(
            "INSERT INTO users (username, full_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
            (username, full_name, generate_password_hash(password), role, now()),
        )
    except Exception:
        return jsonify(error="اسم المستخدم مسجّل مسبقًا"), 409
    audit(g.sess["user_id"], "create_user", "user", cur.lastrowid)
    conn.commit()
    return jsonify(ok=True, id=cur.lastrowid), 201


@app.post("/api/admin/users/<int:uid>/password")
@admin_required
def admin_reset_password(uid):
    d = request.get_json(silent=True) or {}
    password = d.get("password") or ""
    if len(password) < 6:
        return jsonify(error="كلمة المرور 6 أحرف على الأقل"), 400
    conn = db()
    cur = conn.execute("UPDATE users SET password_hash=? WHERE id=?",
                       (generate_password_hash(password), uid))
    if cur.rowcount == 0:
        return jsonify(error="المستخدم غير موجود"), 404
    conn.execute("DELETE FROM sessions WHERE user_id=? AND token<>?", (uid, g.sess["token"]))
    audit(g.sess["user_id"], "reset_password", "user", uid)
    conn.commit()
    return jsonify(ok=True)


@app.delete("/api/admin/users/<int:uid>")
@admin_required
def admin_delete_user(uid):
    if uid == g.sess["user_id"]:
        return jsonify(error="لا يمكنك حذف حسابك الحالي"), 400
    conn = db()
    row = conn.execute("SELECT role FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        return jsonify(error="المستخدم غير موجود"), 404
    if row["role"] == "admin":
        admins = conn.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]
        if admins <= 1:
            return jsonify(error="لا يمكن حذف آخر مدير في النظام"), 400
    try:
        conn.execute("DELETE FROM users WHERE id=?", (uid,))
    except Exception:
        return jsonify(error="لا يمكن حذف مستخدم لديه سجلات محفوظة — احتفظ به للتوثيق"), 409
    audit(g.sess["user_id"], "delete_user", "user", uid)
    conn.commit()
    return jsonify(ok=True)


# ---------------------------------------------------------------- سجل الأحوال
@app.get("/api/status-logs")
@login_required
def list_status_logs():
    q = (request.args.get("q") or "").strip()
    sql = """SELECT s.*, u.full_name AS recorded_by_name
             FROM status_logs s JOIN users u ON u.id = s.recorded_by"""
    params = []
    if q:
        sql += " WHERE s.notes LIKE ? OR s.supervisor LIKE ? OR s.log_date LIKE ?"
        params = [f"%{q}%"] * 3
    sql += " ORDER BY s.created_at DESC LIMIT 200"
    rows = db().execute(sql, params).fetchall()
    return jsonify(items=[dict(r) for r in rows])


@app.post("/api/status-logs")
@login_required
def create_status_log():
    d = request.get_json(silent=True) or {}
    if not (d.get("notes") or d.get("supervisor")):
        return jsonify(error="أدخل موجز البلاغات أو اسم الضابط المناوب"), 400
    conn = db()
    cur = conn.execute(
        """INSERT INTO status_logs
           (log_date, log_time, shift, supervisor, employee_count, reports_count,
            notes, tasks_done, chief_notes, recorded_by, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            d.get("log_date") or time.strftime("%Y-%m-%d"),
            d.get("log_time") or time.strftime("%H:%M"),
            d.get("shift") or "صباحية",
            (d.get("supervisor") or "").strip(),
            int(d.get("employee_count") or 0),
            int(d.get("reports_count") or 0),
            (d.get("notes") or "").strip(),
            (d.get("tasks_done") or "").strip(),
            (d.get("chief_notes") or "").strip(),
            g.sess["user_id"],
            now(),
        ),
    )
    audit(g.sess["user_id"], "create", "status_log", cur.lastrowid)
    conn.commit()
    return jsonify(ok=True, id=cur.lastrowid), 201


# ---------------------------------------------------------------- البلاغات
@app.get("/api/incidents")
@login_required
def list_incidents():
    f = request.args.get("filter", "all")
    sql = """SELECT i.*, u.full_name AS recorded_by_name, c.full_name AS closed_by_name
             FROM incidents i
             JOIN users u ON u.id = i.recorded_by
             LEFT JOIN users c ON c.id = i.closed_by"""
    if f == "open":
        sql += " WHERE i.status = 'open'"
    elif f == "critical":
        sql += " WHERE i.severity = 'critical'"
    sql += " ORDER BY i.created_at DESC LIMIT 300"
    rows = db().execute(sql).fetchall()
    return jsonify(items=[dict(r) for r in rows])


@app.post("/api/incidents")
@login_required
def create_incident():
    d = request.get_json(silent=True) or {}
    title = (d.get("title") or "").strip()
    if not title:
        return jsonify(error="أدخل عنوان البلاغ"), 400
    sev = d.get("severity") if d.get("severity") in ("low", "medium", "critical") else "low"
    conn = db()
    cur = conn.execute(
        """INSERT INTO incidents (title, severity, location, description, status, recorded_by, created_at)
           VALUES (?,?,?,?, 'open', ?, ?)""",
        (title, sev, (d.get("location") or "").strip(),
         (d.get("description") or "").strip(), g.sess["user_id"], now()),
    )
    audit(g.sess["user_id"], "create", "incident", cur.lastrowid)
    conn.commit()
    return jsonify(ok=True, id=cur.lastrowid), 201


@app.post("/api/incidents/<int:inc_id>/close")
@login_required
def close_incident(inc_id):
    conn = db()
    cur = conn.execute(
        "UPDATE incidents SET status='resolved', closed_by=?, closed_at=? WHERE id=? AND status='open'",
        (g.sess["user_id"], now(), inc_id),
    )
    if cur.rowcount == 0:
        return jsonify(error="البلاغ غير موجود أو مغلق مسبقًا"), 404
    audit(g.sess["user_id"], "close", "incident", inc_id)
    conn.commit()
    return jsonify(ok=True)


# ---------------------------------------------------------------- الموقوفون
@app.get("/api/detainees")
@login_required
def list_detainees():
    conn = db()
    rows = conn.execute(
        """SELECT d.*, u.full_name AS recorded_by_name, h.full_name AS handed_by_name
           FROM detainees d
           JOIN users u ON u.id = d.recorded_by
           LEFT JOIN users h ON h.id = d.handed_by
           ORDER BY d.created_at DESC LIMIT 300"""
    ).fetchall()
    is_admin = g.sess["role"] == "admin"
    items = []
    for r in rows:
        d = dict(r)
        if is_admin:
            d["photos"] = [p["filename"] for p in conn.execute(
                "SELECT filename FROM detainee_photos WHERE detainee_id=? ORDER BY id", (r["id"],))]
        else:
            # الموظف: بيانات أساسية فقط — التفاصيل الكاملة والصور للمدير
            d = {k: d[k] for k in ("id", "name", "status", "time_in", "time_out", "ward", "created_at")}
        items.append(d)
    return jsonify(items=items, full_access=is_admin)


@app.post("/api/detainees")
@login_required
def create_detainee():
    if request.content_type and "multipart/form-data" in request.content_type:
        d = request.form
        files = request.files.getlist("photos")
    else:
        d = request.get_json(silent=True) or {}
        files = []
    name = (d.get("name") or "").strip()
    if not (name or (d.get("reason") or "").strip()):
        return jsonify(error="أدخل الاسم أو سبب الاحتجاز"), 400

    # التحقق من الصور قبل أي حفظ
    files = [f for f in files if f and f.filename][:MAX_PHOTOS]
    for f in files:
        ext = os.path.splitext(f.filename)[1].lower()
        if ext not in ALLOWED_EXT:
            return jsonify(error="الصور المسموحة: JPG / PNG / WEBP"), 400
        f.seek(0, os.SEEK_END)
        if f.tell() > MAX_PHOTO_MB * 1024 * 1024:
            return jsonify(error=f"حجم الصورة يتجاوز {MAX_PHOTO_MB} م.ب"), 400
        f.seek(0)

    conn = db()
    cur = conn.execute(
        """INSERT INTO detainees (name, time_in, reason, ward, location, notes, status, recorded_by, created_at)
           VALUES (?,?,?,?,?,?, 'pending', ?, ?)""",
        (name or "—", d.get("time_in") or time.strftime("%H:%M"),
         (d.get("reason") or "").strip(), (d.get("ward") or "").strip(),
         (d.get("location") or "").strip(),
         (d.get("notes") or "").strip(), g.sess["user_id"], now()),
    )
    det_id = cur.lastrowid

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    for f in files:
        ext = os.path.splitext(f.filename)[1].lower()
        fname = f"det{det_id}_{secrets.token_hex(8)}{ext}"
        f.save(os.path.join(UPLOAD_DIR, fname))
        conn.execute("INSERT INTO detainee_photos (detainee_id, filename, created_at) VALUES (?,?,?)",
                     (det_id, fname, now()))

    audit(g.sess["user_id"], "create", "detainee", det_id)
    conn.commit()
    return jsonify(ok=True, id=det_id), 201


@app.get("/media/<path:fname>")
def media(fname):
    # الصور للمدير فقط — التحقق عبر رمز الجلسة في الرابط (وسم <img> لا يرسل ترويسات)
    token = request.args.get("t", "")
    row = db().execute(
        """SELECT u.role FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token = ? AND s.expires_at > ?""", (token, now())
    ).fetchone()
    if not row or row["role"] != "admin":
        return jsonify(error="غير مصرح"), 403
    return send_from_directory(UPLOAD_DIR, fname)


@app.post("/api/detainees/<int:det_id>/handover")
@login_required
def handover_detainee(det_id):
    conn = db()
    cur = conn.execute(
        "UPDATE detainees SET status='handed', time_out=?, handed_by=? WHERE id=? AND status='pending'",
        (time.strftime("%H:%M"), g.sess["user_id"], det_id),
    )
    if cur.rowcount == 0:
        return jsonify(error="الحالة غير موجودة أو سُلِّمت مسبقًا"), 404
    audit(g.sess["user_id"], "handover", "detainee", det_id)
    conn.commit()
    return jsonify(ok=True)



# ---------------------------------------------------------------- البحث الشامل
@app.get("/api/search")
@login_required
def global_search():
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify(status_logs=[], incidents=[], detainees=[])
    like = f"%{q}%"
    conn = db()
    is_admin = g.sess["role"] == "admin"

    logs = conn.execute(
        """SELECT s.id, s.log_date, s.log_time, s.shift, s.supervisor, s.notes, s.tasks_done,
                  u.full_name AS recorded_by_name
           FROM status_logs s JOIN users u ON u.id = s.recorded_by
           WHERE s.notes LIKE ? OR s.supervisor LIKE ? OR s.tasks_done LIKE ?
              OR s.chief_notes LIKE ? OR s.log_date LIKE ?
           ORDER BY s.created_at DESC LIMIT 15""",
        (like, like, like, like, like)).fetchall()

    incidents = conn.execute(
        """SELECT id, title, severity, status, location, created_at FROM incidents
           WHERE title LIKE ? OR location LIKE ? OR description LIKE ?
           ORDER BY created_at DESC LIMIT 15""", (like, like, like)).fetchall()

    if is_admin:
        detainees = conn.execute(
            """SELECT id, name, status, ward, reason, created_at FROM detainees
               WHERE name LIKE ? OR reason LIKE ? OR ward LIKE ? OR location LIKE ? OR notes LIKE ?
               ORDER BY created_at DESC LIMIT 15""",
            (like, like, like, like, like)).fetchall()
    else:
        detainees = conn.execute(
            """SELECT id, name, status, ward, created_at FROM detainees
               WHERE name LIKE ? OR ward LIKE ?
               ORDER BY created_at DESC LIMIT 15""", (like, like)).fetchall()

    return jsonify(
        status_logs=[dict(r) for r in logs],
        incidents=[dict(r) for r in incidents],
        detainees=[dict(r) for r in detainees],
    )


# ---------------------------------------------------------------- الإحصائيات
@app.get("/api/stats")
@login_required
def stats():
    conn = db()
    today = time.strftime("%Y-%m-%d")
    week_ago = now() - 7 * 24 * 60 * 60 * 1000
    one = lambda sql, *p: conn.execute(sql, p).fetchone()[0]
    sev = {
        s: one("SELECT COUNT(*) FROM incidents WHERE severity=?", s)
        for s in ("critical", "medium", "low")
    }
    det = {
        s: one("SELECT COUNT(*) FROM detainees WHERE status=?", s)
        for s in ("pending", "handed")
    }
    return jsonify(
        open_incidents=one("SELECT COUNT(*) FROM incidents WHERE status='open'"),
        critical_open=one("SELECT COUNT(*) FROM incidents WHERE status='open' AND severity='critical'"),
        pending_detainees=det["pending"],
        today_logs=one("SELECT COUNT(*) FROM status_logs WHERE log_date=?", today),
        week_incidents=one("SELECT COUNT(*) FROM incidents WHERE created_at>=?", week_ago),
        incidents_by_severity=sev,
        detainees_by_status=det,
        total_incidents=one("SELECT COUNT(*) FROM incidents"),
        total_logs=one("SELECT COUNT(*) FROM status_logs"),
    )


# ---------------------------------------------------------------- القسم السري
@app.post("/api/secret/pin")
@login_required
def set_pin():
    d = request.get_json(silent=True) or {}
    pin = str(d.get("pin") or "")
    if len(pin) != 4 or not pin.isdigit():
        return jsonify(error="الرمز 4 أرقام"), 400
    conn = db()
    if g.sess["has_pin"]:
        return jsonify(error="الرمز مضبوط مسبقًا"), 409
    conn.execute("UPDATE users SET secret_pin_hash=? WHERE id=?",
                 (generate_password_hash(pin), g.sess["user_id"]))
    conn.execute("UPDATE sessions SET secret_ok=1 WHERE token=?", (g.sess["token"],))
    audit(g.sess["user_id"], "set_pin", "user", g.sess["user_id"])
    conn.commit()
    return jsonify(ok=True)


@app.post("/api/secret/unlock")
@login_required
def unlock_secret():
    d = request.get_json(silent=True) or {}
    pin = str(d.get("pin") or "")
    row = db().execute("SELECT secret_pin_hash FROM users WHERE id=?",
                       (g.sess["user_id"],)).fetchone()
    if not row["secret_pin_hash"]:
        return jsonify(error="لم يُضبط رمز بعد", needs_setup=True), 409
    if not check_password_hash(row["secret_pin_hash"], pin):
        return jsonify(error="رمز غير صحيح"), 403
    db().execute("UPDATE sessions SET secret_ok=1 WHERE token=?", (g.sess["token"],))
    db().commit()
    return jsonify(ok=True)


@app.get("/api/secret/tasks")
@secret_required
def list_secret_tasks():
    rows = db().execute(
        """SELECT t.*, u.full_name AS recorded_by_name
           FROM secret_tasks t JOIN users u ON u.id = t.recorded_by
           ORDER BY t.created_at DESC LIMIT 300"""
    ).fetchall()
    return jsonify(items=[dict(r) for r in rows])


@app.post("/api/secret/tasks")
@secret_required
def create_secret_task():
    d = request.get_json(silent=True) or {}
    title = (d.get("title") or "").strip()
    if not title:
        return jsonify(error="أدخل عنوان المهمة"), 400
    conn = db()
    cur = conn.execute(
        """INSERT INTO secret_tasks (title, assignee, priority, details, status, recorded_by, created_at)
           VALUES (?,?,?,?, 'open', ?, ?)""",
        (title, (d.get("assignee") or "").strip(),
         d.get("priority") if d.get("priority") in ("عادية", "عالية") else "عادية",
         (d.get("details") or "").strip(), g.sess["user_id"], now()),
    )
    audit(g.sess["user_id"], "create", "secret_task", cur.lastrowid)
    conn.commit()
    return jsonify(ok=True, id=cur.lastrowid), 201


@app.post("/api/secret/tasks/<int:task_id>/done")
@secret_required
def finish_secret_task(task_id):
    conn = db()
    cur = conn.execute("UPDATE secret_tasks SET status='done' WHERE id=? AND status='open'", (task_id,))
    if cur.rowcount == 0:
        return jsonify(error="المهمة غير موجودة أو منجزة"), 404
    audit(g.sess["user_id"], "done", "secret_task", task_id)
    conn.commit()
    return jsonify(ok=True)


# ---------------------------------------------------------------- الواجهة
@app.get("/")
def index():
    return render_template("index.html")


if __name__ == "__main__":
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        lan_ip = "عنوان-جهازك"
    print("=" * 52)
    print("▶ نظام الأحوال يعمل الآن")
    print(f"   من هذا الجهاز : http://localhost:5000")
    print(f"   من الهاتف     : http://{lan_ip}:5000")
    print("   (الهاتف والجهاز على نفس شبكة الواي فاي)")
    print("=" * 52)
    app.run(host="0.0.0.0", port=5000, debug=False)
