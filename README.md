# Simple School Management System (SchoolMS)

A lightweight, self-contained School Management web application built with **Python (Flask)** and **SQLite**.

## Features
- **Admin Login**: Session-based authentication with password hashing (default: `admin` / `admin123`).
- **Dashboard**: Overview of total students, teachers, classes, subjects, and today's attendance summary.
- **Students Management**: Add, edit, delete, filter by class, and search students.
- **Teachers Management**: Add, edit, delete, and search teachers.
- **Classes & Subjects**: Manage classes (with homeroom teachers and student counts) and subjects.
- **Daily Attendance**: Mark students Present, Late, or Absent by date and class with optional notes.

## Quick Start

```powershell
# 1. Activate the virtual environment (already created)
.\.venv\Scripts\Activate.ps1

# 2. Run the app
python app.py
```

Then open **http://127.0.0.1:5000** in your browser.
