#!/usr/bin/env python3
"""Standalone script to run preview cleanup using the app's DB and upload folder.

This script prints the counts of deleted DB rows and image files.
"""
import os
import sqlite3
import json

here = os.path.abspath(os.path.dirname(__file__))
webapp_root = os.path.abspath(os.path.join(here, '..'))
USER_DB = os.path.join(webapp_root, 'users.db')
UPLOAD_DIR = os.path.join(webapp_root, 'static', 'uploads')

if not os.path.exists(USER_DB):
    print(f"Database not found: {USER_DB}")
    raise SystemExit(1)

deleted_rows = 0
deleted_files = 0
conn = None
try:
    conn = sqlite3.connect(USER_DB)
    c = conn.cursor()
    # check schema for image_path
    try:
        c.execute("PRAGMA table_info(species)")
        cols = [col[1] for col in c.fetchall()]
    except Exception:
        cols = []
    if 'image_path' in cols:
        c.execute("SELECT id, image_path FROM species WHERE description LIKE 'Captured at %'")
        rows = c.fetchall()
    else:
        c.execute("SELECT id, NULL as image_path FROM species WHERE description LIKE 'Captured at %'")
        rows = c.fetchall()
    for r in rows:
        sid = r[0]
        img = r[1]
        if img:
            img_abs = os.path.normpath(os.path.join(webapp_root, 'static', img))
            if img_abs.startswith(os.path.normpath(UPLOAD_DIR)) and os.path.exists(img_abs):
                try:
                    os.remove(img_abs)
                    deleted_files += 1
                except Exception as e:
                    print(f"Failed to delete file {img_abs}: {e}")
        try:
            c.execute("DELETE FROM species WHERE id = ?", (sid,))
            deleted_rows += 1
        except Exception as e:
            print(f"Failed to delete DB row {sid}: {e}")
    conn.commit()
finally:
    if conn:
        conn.close()

print(json.dumps({'deleted_rows': deleted_rows, 'deleted_files': deleted_files}, indent=2))
