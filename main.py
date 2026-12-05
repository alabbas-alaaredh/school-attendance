import csv
import hmac
import io
import os
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

import streamlit as st


DB_PATH = Path(__file__).with_name("attendance.db")
OPTIONS = ["Present", "Absent", "Late", "Excused"]
CLASSES = {
    "Class 10M": ["Adam Ali", "Lina Omar", "Noor Sami", "Rami Adel", "Sara Zaid"],
    "Class 10B": ["Dana Ali", "Kareem Sami", "Maya Omar", "Yazan Adel"],
}


def initialize_database():
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, class_name TEXT NOT NULL,
                UNIQUE (class_name, name)
            );
            CREATE TABLE IF NOT EXISTS attendance (
                student_id INTEGER NOT NULL REFERENCES students(id),
                day TEXT NOT NULL, status TEXT NOT NULL
                CHECK (status IN ('Present', 'Absent', 'Late', 'Excused')),
                PRIMARY KEY (student_id, day)
            );
        """)
        for group, names in CLASSES.items():
            db.executemany("INSERT OR IGNORE INTO students(class_name,name) VALUES (?,?)",
                           [(group, name) for name in names])


def load_students(group, day):
    with closing(sqlite3.connect(DB_PATH)) as db:
        return db.execute("""
            SELECT s.id, s.name, a.status FROM students AS s
            LEFT JOIN attendance AS a ON a.student_id=s.id AND a.day=?
            WHERE s.class_name=? ORDER BY s.name
        """, (day.isoformat(), group)).fetchall()


def validate_attendance(records):
    return bool(records) and all(status in OPTIONS for status in records.values())


def save_attendance(day, records):
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executemany("""
            INSERT INTO attendance(student_id,day,status) VALUES (?,?,?)
            ON CONFLICT(student_id,day) DO UPDATE SET status=excluded.status
        """, [(sid, day.isoformat(), status) for sid, status in records.items()])


def calculate_summary(records):
    totals = dict.fromkeys(OPTIONS, 0)
    for status in records.values():
        if status in totals:
            totals[status] += 1
    return totals


def generate_report(group, day, students):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Class", "Student ID", "Student", "Status"])
    for sid, name, status in students:
        writer.writerow([day.isoformat(), group, sid, name, status or "Not recorded"])
    return output.getvalue()


def login():
    # Demo credentials for fictional records. Environment variables allow overrides.
    accounts = {"teacher": os.getenv("TEACHER_PASSWORD", "Teacher123!"),
                "admin": os.getenv("ADMIN_PASSWORD", "Admin123!")}
    with st.form("login"):
        username = st.text_input("Username").strip().lower()
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log in")
    if submitted:
        if username in accounts and hmac.compare_digest(password.encode(), accounts[username].encode()):
            st.session_state.role = username
            st.rerun()
        st.error("Incorrect username or password.")


def main():
    st.set_page_config(page_title="School Attendance", layout="wide")
    st.title("School Attendance")
    initialize_database()
    if "role" not in st.session_state:
        login()
        return
    role = st.session_state.role
    st.sidebar.write(f"Signed in as {role}")
    if st.sidebar.button("Log out"):
        st.session_state.clear()
        st.rerun()
    group = st.selectbox("Class", list(CLASSES))
    day = st.date_input("Attendance date", date.today())
    if not day:
        st.info("Choose a date to load attendance.")
        return
    students = load_students(group, day)
    rows = [{"ID": sid, "Student": name, "Status": status or ""} for sid, name, status in students]
    if role == "teacher":
        rows = st.data_editor(
            rows, disabled=["ID", "Student"], hide_index=True,
            column_config={"Status": st.column_config.SelectboxColumn("Status", options=[""] + OPTIONS)},
            key=f"register_{group}_{day}"
        )
    else:
        st.dataframe([{**row, "Status": row["Status"] or "Not recorded"} for row in rows],
                     hide_index=True)
        st.download_button("Download CSV", generate_report(group, day, students),
                           file_name=f"{group}_{day}.csv", mime="text/csv")
    records = {row["ID"]: row["Status"] for row in rows}
    for col, (status, count) in zip(st.columns(4), calculate_summary(records).items()):
        col.metric(status, count)
    if role == "teacher" and st.button("Save attendance"):
        if validate_attendance(records):
            save_attendance(day, records)
            st.success(f"Saved attendance for {group} on {day}.")
        else:
            st.error("Choose a status for every student before saving.")


if __name__ == "__main__":
    main()
