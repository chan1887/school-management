import os
import sqlite3
from datetime import date
from werkzeug.security import generate_password_hash

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "school.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS teachers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT DEFAULT '',
            specialty TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS classes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            room TEXT DEFAULT '',
            teacher_id INTEGER,
            FOREIGN KEY (teacher_id) REFERENCES teachers(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            code TEXT UNIQUE NOT NULL,
            class_id INTEGER,
            teacher_id INTEGER,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE SET NULL,
            FOREIGN KEY (teacher_id) REFERENCES teachers(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            sex TEXT DEFAULT '',
            email TEXT UNIQUE NOT NULL,
            phone TEXT DEFAULT '',
            date_of_birth TEXT DEFAULT '',
            class_id INTEGER,
            subject_id INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE SET NULL,
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            attendance_date TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('Present', 'Absent', 'Late')),
            note TEXT DEFAULT '',
            UNIQUE(student_id, attendance_date),
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
        );
        """
    )

    # Ensure subject_id and sex exist on older databases
    student_cols = [r[1] for r in cur.execute("PRAGMA table_info(students)").fetchall()]
    if "subject_id" not in student_cols:
        cur.execute("ALTER TABLE students ADD COLUMN subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL")
    if "sex" not in student_cols:
        cur.execute("ALTER TABLE students ADD COLUMN sex TEXT DEFAULT ''")

    # Seed default admin if none exists
    admin_count = cur.execute("SELECT COUNT(*) FROM admins").fetchone()[0]
    if admin_count == 0:
        cur.execute(
            "INSERT INTO admins (username, password_hash, full_name) VALUES (?, ?, ?)",
            ("admin", generate_password_hash("admin123"), "School Administrator"),
        )

    # Seed sample data only if database is completely fresh
    teacher_count = cur.execute("SELECT COUNT(*) FROM teachers").fetchone()[0]
    class_count = cur.execute("SELECT COUNT(*) FROM classes").fetchone()[0]
    if teacher_count == 0 and class_count == 0:
        cur.executemany(
            "INSERT INTO teachers (full_name, email, phone, specialty) VALUES (?, ?, ?, ?)",
            [
                ("Sarah Jenkins", "s.jenkins@school.edu", "555-0101", "Design"),
                ("David Chen", "d.chen@school.edu", "555-0102", "Microsoft Office"),
            ],
        )

        cur.executemany(
            "INSERT INTO classes (name, room, teacher_id) VALUES (?, ?, ?)",
            [
                ("Design", "Lab 1", 1),
                ("Microsoft Office", "Lab 2", 2),
            ],
        )

        cur.executemany(
            "INSERT INTO subjects (name, code, class_id, teacher_id) VALUES (?, ?, ?, ?)",
            [
                ("Adobe Photoshop level 1", "DES-PS1", 1, 1),
                ("Adobe Photoshop level 2", "DES-PS2", 1, 1),
                ("Adobe Photoshop level 1 and 2", "DES-PS12", 1, 1),
                ("Ms - Word", "OFF-WORD", 2, 2),
                ("Ms - Excel", "OFF-EXCEL", 2, 2),
                ("Ms - Power Point", "OFF-PPT", 2, 2),
                ("Internet", "OFF-NET", 2, 2),
                ("Ms W+E+P+IN", "OFF-ALL", 2, 2),
            ],
        )

        cur.executemany(
            "INSERT INTO students (full_name, sex, email, phone, date_of_birth, subject_id) VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("Alex Rivera", "Male", "alex.rivera@student.edu", "555-1001", "2010-04-15", 1),
                ("Maya Patel", "Female", "maya.patel@student.edu", "555-1002", "2010-08-22", 3),
                ("Liam O'Connor", "Male", "liam.oconnor@student.edu", "555-1003", "2010-11-03", 4),
                ("Chloe Kim", "Female", "chloe.kim@student.edu", "555-1004", "2009-02-19", 8),
            ],
        )

        today_str = date.today().isoformat()
        cur.executemany(
            "INSERT INTO attendance (student_id, attendance_date, status, note) VALUES (?, ?, ?, ?)",
            [
                (1, today_str, "Present", ""),
                (2, today_str, "Present", ""),
                (3, today_str, "Late", "Bus delayed"),
                (4, today_str, "Absent", "Sick leave"),
            ],
        )

    conn.commit()
    conn.close()
