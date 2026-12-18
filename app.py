import io
import os
import sqlite3
from datetime import date, timedelta
from functools import wraps

from flask import Flask, flash, g, jsonify, redirect, render_template, request, send_file, session, url_for
from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from werkzeug.security import check_password_hash

from db import get_db, init_db

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-school-management-secret-key")


def get_conn():
    if "db" not in g:
        g.db = get_db()
    return g.db


@app.teardown_appcontext
def close_conn(_exception):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin_id"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        db = get_conn()
        admin = db.execute(
            "SELECT * FROM admins WHERE username = ?", (username,)
        ).fetchone()

        if admin and check_password_hash(admin["password_hash"], password):
            session["admin_id"] = admin["id"]
            session["admin_name"] = admin["full_name"]
            flash(f"Welcome back, {admin['full_name']}!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "error")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@app.route("/")
@login_required
def dashboard():
    db = get_conn()
    today_str = date.today().isoformat()

    stats = {
        "students": db.execute("SELECT COUNT(*) FROM students").fetchone()[0],
        "teachers": db.execute("SELECT COUNT(*) FROM teachers").fetchone()[0],
        "classes": db.execute("SELECT COUNT(*) FROM classes").fetchone()[0],
        "subjects": db.execute("SELECT COUNT(*) FROM subjects").fetchone()[0],
    }

    att_rows = db.execute(
        "SELECT status, COUNT(*) as cnt FROM attendance WHERE attendance_date = ? GROUP BY status",
        (today_str,),
    ).fetchall()
    att_summary = {"Present": 0, "Absent": 0, "Late": 0}
    for row in att_rows:
        att_summary[row["status"]] = row["cnt"]

    recent_students = db.execute(
        """
        SELECT s.*, sub.name AS subject_name
        FROM students s
        LEFT JOIN subjects sub ON s.subject_id = sub.id
        ORDER BY s.id DESC
        LIMIT 5
        """
    ).fetchall()

    return render_template(
        "dashboard.html",
        stats=stats,
        att_summary=att_summary,
        today=today_str,
        recent_students=recent_students,
    )


@app.route("/api/analytics")
@login_required
def api_analytics():
    db = get_conn()
    period = request.args.get("range", "week").lower()
    today = date.today()

    if period == "day":
        day_str = today.isoformat()
        rows = db.execute(
            "SELECT status, COUNT(*) AS cnt FROM attendance WHERE attendance_date = ? GROUP BY status",
            (day_str,),
        ).fetchall()
        counts = {"Present": 0, "Late": 0, "Absent": 0}
        for r in rows:
            counts[r["status"]] = r["cnt"]
        return jsonify(
            {
                "range": "day",
                "labels": [today.strftime("%b %d")],
                "present": [counts["Present"]],
                "late": [counts["Late"]],
                "absent": [counts["Absent"]],
            }
        )

    if period == "month":
        days = [today - timedelta(days=i) for i in range(29, -1, -1)]
        start_str = days[0].isoformat()
        rows = db.execute(
            """
            SELECT attendance_date, status, COUNT(*) AS cnt
            FROM attendance
            WHERE attendance_date >= ?
            GROUP BY attendance_date, status
            """,
            (start_str,),
        ).fetchall()
        lookup = {}
        for r in rows:
            lookup[(r["attendance_date"], r["status"])] = r["cnt"]
        return jsonify(
            {
                "range": "month",
                "labels": [d.strftime("%b %d") for d in days],
                "present": [lookup.get((d.isoformat(), "Present"), 0) for d in days],
                "late": [lookup.get((d.isoformat(), "Late"), 0) for d in days],
                "absent": [lookup.get((d.isoformat(), "Absent"), 0) for d in days],
            }
        )

    if period == "year":
        months = []
        y, m = today.year, today.month
        for _ in range(12):
            months.append((y, m))
            m -= 1
            if m == 0:
                m = 12
                y -= 1
        months.reverse()
        start_ym = f"{months[0][0]:04d}-{months[0][1]:02d}"
        rows = db.execute(
            """
            SELECT substr(attendance_date, 1, 7) AS ym, status, COUNT(*) AS cnt
            FROM attendance
            WHERE substr(attendance_date, 1, 7) >= ?
            GROUP BY ym, status
            """,
            (start_ym,),
        ).fetchall()
        lookup = {}
        for r in rows:
            lookup[(r["ym"], r["status"])] = r["cnt"]
        labels, present, late, absent = [], [], [], []
        for yr, mo in months:
            ym = f"{yr:04d}-{mo:02d}"
            labels.append(date(yr, mo, 1).strftime("%b %Y"))
            present.append(lookup.get((ym, "Present"), 0))
            late.append(lookup.get((ym, "Late"), 0))
            absent.append(lookup.get((ym, "Absent"), 0))
        return jsonify(
            {
                "range": "year",
                "labels": labels,
                "present": present,
                "late": late,
                "absent": absent,
            }
        )

    # Default: week (last 7 days)
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    start_str = days[0].isoformat()
    rows = db.execute(
        """
        SELECT attendance_date, status, COUNT(*) AS cnt
        FROM attendance
        WHERE attendance_date >= ?
        GROUP BY attendance_date, status
        """,
        (start_str,),
    ).fetchall()
    lookup = {}
    for r in rows:
        lookup[(r["attendance_date"], r["status"])] = r["cnt"]
    return jsonify(
        {
            "range": "week",
            "labels": [d.strftime("%a %d") for d in days],
            "present": [lookup.get((d.isoformat(), "Present"), 0) for d in days],
            "late": [lookup.get((d.isoformat(), "Late"), 0) for d in days],
            "absent": [lookup.get((d.isoformat(), "Absent"), 0) for d in days],
        }
    )


# ---------------------------------------------------------------------------
# Students CRUD & Search
# ---------------------------------------------------------------------------
@app.route("/students")
@login_required
def students():
    db = get_conn()
    q = request.args.get("q", "").strip()
    subject_filter = request.args.get("subject_id", "").strip()

    query = """
        SELECT s.*, sub.name AS subject_name, c.name AS category_name
        FROM students s
        LEFT JOIN subjects sub ON s.subject_id = sub.id
        LEFT JOIN classes c ON sub.class_id = c.id
        WHERE 1=1
    """
    params = []
    if q:
        query += " AND (s.full_name LIKE ? OR s.email LIKE ? OR s.phone LIKE ?)"
        like_q = f"%{q}%"
        params.extend([like_q, like_q, like_q])
    if subject_filter:
        query += " AND s.subject_id = ?"
        params.append(subject_filter)
    query += " ORDER BY s.full_name ASC"

    student_list = db.execute(query, params).fetchall()
    subjects_list = db.execute(
        """
        SELECT sub.*, COALESCE(c.name, 'Other') AS category_name
        FROM subjects sub
        LEFT JOIN classes c ON sub.class_id = c.id
        ORDER BY c.name ASC, sub.name ASC
        """
    ).fetchall()
    return render_template(
        "students.html",
        students=student_list,
        subjects=subjects_list,
        q=q,
        subject_filter=subject_filter,
    )


@app.route("/students/save", methods=["POST"])
@login_required
def save_student():
    db = get_conn()
    student_id = request.form.get("id", "").strip()
    full_name = request.form.get("full_name", "").strip()
    sex = request.form.get("sex", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    dob = request.form.get("date_of_birth", "").strip()
    subject_id = request.form.get("subject_id") or None

    if not full_name or not email:
        flash("Full name and email are required.", "error")
        return redirect(url_for("students"))

    try:
        if student_id:
            db.execute(
                """
                UPDATE students
                SET full_name = ?, sex = ?, email = ?, phone = ?, date_of_birth = ?, subject_id = ?
                WHERE id = ?
                """,
                (full_name, sex, email, phone, dob, subject_id, student_id),
            )
            flash("Student updated successfully.", "success")
        else:
            cur = db.execute(
                """
                INSERT INTO students (full_name, sex, email, phone, date_of_birth, subject_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (full_name, sex, email, phone, dob, subject_id),
            )
            new_id = cur.lastrowid
            db.commit()
            flash("Student added successfully.", "success")
            return redirect(url_for("students", new_id=new_id))
        db.commit()
    except sqlite3.IntegrityError:
        flash("A student with that email already exists.", "error")

    return redirect(url_for("students"))


@app.route("/students/delete/<int:student_id>", methods=["POST"])
@login_required
def delete_student(student_id):
    db = get_conn()
    db.execute("DELETE FROM students WHERE id = ?", (student_id,))
    db.commit()
    flash("Student deleted.", "info")
    return redirect(url_for("students"))


@app.route("/students/bulk-delete", methods=["POST"])
@login_required
def bulk_delete_students():
    ids = [i for i in request.form.getlist("student_ids") if i.isdigit()]
    if not ids:
        flash("No students selected.", "error")
        return redirect(url_for("students"))

    db = get_conn()
    placeholders = ",".join("?" for _ in ids)
    db.execute(f"DELETE FROM students WHERE id IN ({placeholders})", ids)
    db.commit()
    flash(f"Deleted {len(ids)} student(s).", "info")
    return redirect(url_for("students"))


# ---------------------------------------------------------------------------
# Teachers CRUD & Search
# ---------------------------------------------------------------------------
@app.route("/teachers")
@login_required
def teachers():
    db = get_conn()
    q = request.args.get("q", "").strip()
    query = "SELECT * FROM teachers WHERE 1=1"
    params = []
    if q:
        query += " AND (full_name LIKE ? OR email LIKE ? OR specialty LIKE ?)"
        like_q = f"%{q}%"
        params.extend([like_q, like_q, like_q])
    query += " ORDER BY full_name ASC"

    teacher_list = db.execute(query, params).fetchall()
    return render_template("teachers.html", teachers=teacher_list, q=q)


@app.route("/teachers/save", methods=["POST"])
@login_required
def save_teacher():
    db = get_conn()
    teacher_id = request.form.get("id", "").strip()
    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    specialty = request.form.get("specialty", "").strip()

    if not full_name or not email:
        flash("Full name and email are required.", "error")
        return redirect(url_for("teachers"))

    try:
        if teacher_id:
            db.execute(
                """
                UPDATE teachers
                SET full_name = ?, email = ?, phone = ?, specialty = ?
                WHERE id = ?
                """,
                (full_name, email, phone, specialty, teacher_id),
            )
            flash("Teacher updated successfully.", "success")
        else:
            db.execute(
                """
                INSERT INTO teachers (full_name, email, phone, specialty)
                VALUES (?, ?, ?, ?)
                """,
                (full_name, email, phone, specialty),
            )
            flash("Teacher added successfully.", "success")
        db.commit()
    except sqlite3.IntegrityError:
        flash("A teacher with that email already exists.", "error")

    return redirect(url_for("teachers"))


@app.route("/teachers/delete/<int:teacher_id>", methods=["POST"])
@login_required
def delete_teacher(teacher_id):
    db = get_conn()
    db.execute("DELETE FROM teachers WHERE id = ?", (teacher_id,))
    db.commit()
    flash("Teacher deleted.", "info")
    return redirect(url_for("teachers"))


# ---------------------------------------------------------------------------
# Classes & Subjects CRUD
# ---------------------------------------------------------------------------
@app.route("/classes")
@login_required
def classes():
    db = get_conn()
    classes_list = db.execute(
        """
        SELECT c.*, t.full_name AS teacher_name,
               (SELECT COUNT(*) FROM students s WHERE s.class_id = c.id) AS student_count
        FROM classes c
        LEFT JOIN teachers t ON c.teacher_id = t.id
        ORDER BY c.name ASC
        """
    ).fetchall()

    subjects_list = db.execute(
        """
        SELECT sub.*, c.name AS class_name, t.full_name AS teacher_name,
               (SELECT COUNT(*) FROM students s WHERE s.subject_id = sub.id) AS student_count
        FROM subjects sub
        LEFT JOIN classes c ON sub.class_id = c.id
        LEFT JOIN teachers t ON sub.teacher_id = t.id
        ORDER BY c.name ASC, sub.name ASC
        """
    ).fetchall()

    teachers_list = db.execute("SELECT * FROM teachers ORDER BY full_name ASC").fetchall()
    return render_template(
        "classes.html",
        classes=classes_list,
        subjects=subjects_list,
        teachers=teachers_list,
    )


@app.route("/classes/save", methods=["POST"])
@login_required
def save_class():
    db = get_conn()
    class_id = request.form.get("id", "").strip()
    name = request.form.get("name", "").strip()
    room = request.form.get("room", "").strip()
    teacher_id = request.form.get("teacher_id") or None

    if not name:
        flash("Class name is required.", "error")
        return redirect(url_for("classes"))

    try:
        if class_id:
            db.execute(
                "UPDATE classes SET name = ?, room = ?, teacher_id = ? WHERE id = ?",
                (name, room, teacher_id, class_id),
            )
            flash("Class updated successfully.", "success")
        else:
            db.execute(
                "INSERT INTO classes (name, room, teacher_id) VALUES (?, ?, ?)",
                (name, room, teacher_id),
            )
            flash("Class added successfully.", "success")
        db.commit()
    except sqlite3.IntegrityError:
        flash("A class with that name already exists.", "error")

    return redirect(url_for("classes"))


@app.route("/classes/delete/<int:class_id>", methods=["POST"])
@login_required
def delete_class(class_id):
    db = get_conn()
    db.execute("DELETE FROM classes WHERE id = ?", (class_id,))
    db.commit()
    flash("Class deleted.", "info")
    return redirect(url_for("classes"))


@app.route("/subjects/save", methods=["POST"])
@login_required
def save_subject():
    db = get_conn()
    subject_id = request.form.get("id", "").strip()
    name = request.form.get("name", "").strip()
    code = request.form.get("code", "").strip()
    class_id = request.form.get("class_id") or None
    teacher_id = request.form.get("teacher_id") or None

    if not name or not code:
        flash("Subject name and code are required.", "error")
        return redirect(url_for("classes"))

    try:
        if subject_id:
            db.execute(
                """
                UPDATE subjects
                SET name = ?, code = ?, class_id = ?, teacher_id = ?
                WHERE id = ?
                """,
                (name, code, class_id, teacher_id, subject_id),
            )
            flash("Subject updated successfully.", "success")
        else:
            db.execute(
                """
                INSERT INTO subjects (name, code, class_id, teacher_id)
                VALUES (?, ?, ?, ?)
                """,
                (name, code, class_id, teacher_id),
            )
            flash("Subject added successfully.", "success")
        db.commit()
    except sqlite3.IntegrityError:
        flash("A subject with that code already exists.", "error")

    return redirect(url_for("classes"))


@app.route("/subjects/delete/<int:subject_id>", methods=["POST"])
@login_required
def delete_subject(subject_id):
    db = get_conn()
    db.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
    db.commit()
    flash("Subject deleted.", "info")
    return redirect(url_for("classes"))


# ---------------------------------------------------------------------------
# Daily Attendance
# ---------------------------------------------------------------------------
@app.route("/attendance", methods=["GET", "POST"])
@login_required
def attendance():
    db = get_conn()
    selected_date = request.values.get("date", date.today().isoformat())
    subject_filter = request.values.get("subject_id", "").strip()

    if request.method == "POST":
        student_ids = request.form.getlist("student_id")
        for sid in student_ids:
            status = request.form.get(f"status_{sid}", "Present")
            note = request.form.get(f"note_{sid}", "").strip()
            if status not in ("Present", "Absent", "Late"):
                status = "Present"
            db.execute(
                """
                INSERT INTO attendance (student_id, attendance_date, status, note)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(student_id, attendance_date)
                DO UPDATE SET status = excluded.status, note = excluded.note
                """,
                (sid, selected_date, status, note),
            )
        db.commit()
        flash(f"Attendance saved for {selected_date}.", "success")
        return redirect(
            url_for("attendance", date=selected_date, subject_id=subject_filter)
        )

    query = """
        SELECT s.id, s.full_name, sub.name AS subject_name,
               COALESCE(a.status, 'Present') AS status,
               COALESCE(a.note, '') AS note,
               a.id AS attendance_id
        FROM students s
        LEFT JOIN subjects sub ON s.subject_id = sub.id
        LEFT JOIN attendance a ON a.student_id = s.id AND a.attendance_date = ?
        WHERE 1=1
    """
    params = [selected_date]
    if subject_filter:
        query += " AND s.subject_id = ?"
        params.append(subject_filter)
    query += " ORDER BY sub.name ASC, s.full_name ASC"

    records = db.execute(query, params).fetchall()
    subjects_list = db.execute(
        """
        SELECT sub.*, COALESCE(c.name, 'Other') AS category_name
        FROM subjects sub
        LEFT JOIN classes c ON sub.class_id = c.id
        ORDER BY c.name ASC, sub.name ASC
        """
    ).fetchall()

    return render_template(
        "attendance.html",
        records=records,
        subjects=subjects_list,
        selected_date=selected_date,
        subject_filter=subject_filter,
    )


# ---------------------------------------------------------------------------
# Export to Excel (.xlsx) & PDF (.pdf)
# ---------------------------------------------------------------------------
def _build_excel(title, headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1877F2", end_color="1877F2", fill_type="solid")

    ws.append(headers)
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill

    for row in rows:
        ws.append(row)

    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 40)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _build_pdf(title, headers, rows):
    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 10, title, ln=True)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(0, 6, f"Generated on {date.today().isoformat()}", ln=True)
    pdf.ln(3)

    page_width = pdf.w - 2 * pdf.l_margin
    col_w = page_width / max(len(headers), 1)

    pdf.set_fill_color(24, 119, 242)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 10)
    for h in headers:
        pdf.cell(col_w, 8, str(h)[:30], border=1, fill=True)
    pdf.ln()

    pdf.set_text_color(20, 20, 20)
    pdf.set_font("Helvetica", "", 9)
    for idx, row in enumerate(rows):
        if idx % 2 == 1:
            pdf.set_fill_color(245, 247, 250)
            fill = True
        else:
            fill = False
        for val in row:
            text = str(val or "").encode("latin-1", "replace").decode("latin-1")
            pdf.cell(col_w, 7, text[:35], border=1, fill=fill)
        pdf.ln()

    buf = io.BytesIO(bytes(pdf.output()))
    buf.seek(0)
    return buf


@app.route("/export/<entity>/<fmt>")
@login_required
def export_data(entity, fmt):
    db = get_conn()
    if fmt not in ("excel", "pdf"):
        flash("Unsupported export format.", "error")
        return redirect(url_for("dashboard"))

    if entity == "students":
        q = request.args.get("q", "").strip()
        subject_filter = request.args.get("subject_id", "").strip()
        query = """
            SELECT s.full_name, COALESCE(s.sex, ''), s.email, s.phone, s.date_of_birth, COALESCE(sub.name, 'Unassigned')
            FROM students s
            LEFT JOIN subjects sub ON s.subject_id = sub.id
            WHERE 1=1
        """
        params = []
        if q:
            query += " AND (s.full_name LIKE ? OR s.email LIKE ? OR s.phone LIKE ?)"
            like_q = f"%{q}%"
            params.extend([like_q, like_q, like_q])
        if subject_filter:
            query += " AND s.subject_id = ?"
            params.append(subject_filter)
        query += " ORDER BY s.full_name ASC"
        rows = [list(r) for r in db.execute(query, params).fetchall()]
        title = "Students List"
        headers = ["Full Name", "Sex", "Email", "Phone", "Date of Birth", "Subject"]
        filename = f"students_{date.today().isoformat()}"

    elif entity == "teachers":
        q = request.args.get("q", "").strip()
        query = "SELECT full_name, email, phone, specialty FROM teachers WHERE 1=1"
        params = []
        if q:
            query += " AND (full_name LIKE ? OR email LIKE ? OR specialty LIKE ?)"
            like_q = f"%{q}%"
            params.extend([like_q, like_q, like_q])
        query += " ORDER BY full_name ASC"
        rows = [list(r) for r in db.execute(query, params).fetchall()]
        title = "Teachers List"
        headers = ["Full Name", "Email", "Phone", "Specialty"]
        filename = f"teachers_{date.today().isoformat()}"

    elif entity == "attendance":
        selected_date = request.args.get("date", date.today().isoformat())
        subject_filter = request.args.get("subject_id", "").strip()
        query = """
            SELECT s.full_name, COALESCE(sub.name, 'Unassigned'),
                   COALESCE(a.status, 'Present'), COALESCE(a.note, '')
            FROM students s
            LEFT JOIN subjects sub ON s.subject_id = sub.id
            LEFT JOIN attendance a ON a.student_id = s.id AND a.attendance_date = ?
            WHERE 1=1
        """
        params = [selected_date]
        if subject_filter:
            query += " AND s.subject_id = ?"
            params.append(subject_filter)
        query += " ORDER BY sub.name ASC, s.full_name ASC"
        rows = [list(r) for r in db.execute(query, params).fetchall()]
        title = f"Attendance Report ({selected_date})"
        headers = ["Student", "Subject", "Status", "Note"]
        filename = f"attendance_{selected_date}"

    else:
        flash("Unknown export type.", "error")
        return redirect(url_for("dashboard"))

    if fmt == "excel":
        buf = _build_excel(title, headers, rows)
        return send_file(
            buf,
            as_attachment=True,
            download_name=f"{filename}.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    buf = _build_pdf(title, headers, rows)
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"{filename}.pdf",
        mimetype="application/pdf",
    )


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)
