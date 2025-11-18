#!/usr/bin/env python3
import sqlite3, os, json
here = os.path.abspath(os.path.dirname(__file__))
webapp_root = os.path.abspath(os.path.join(here, '..'))
USER_DB = os.path.join(webapp_root, 'users.db')
if not os.path.exists(USER_DB):
    print('No database found at', USER_DB)
    raise SystemExit(1)
conn = sqlite3.connect(USER_DB)
c = conn.cursor()
try:
    c.execute("PRAGMA table_info(species)")
    cols = [col[1] for col in c.fetchall()]
    print('species table columns:', cols)
    if 'image_path' in cols:
        c.execute('SELECT id,name,description,image_path FROM species')
        rows = c.fetchall()
        print(json.dumps([{'id':r[0],'name':r[1],'description':r[2],'image_path':r[3]} for r in rows], indent=2))
    else:
        c.execute('SELECT id,name,description FROM species')
        rows = c.fetchall()
        print(json.dumps([{'id':r[0],'name':r[1],'description':r[2]} for r in rows], indent=2))
finally:
    conn.close()
