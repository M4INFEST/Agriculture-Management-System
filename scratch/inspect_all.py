import sys, sqlite3, json
sys.stdout.reconfigure(encoding='utf-8')

conn = sqlite3.connect('backend/field_data.db')
cur = conn.cursor()

tables = cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
print("=== TABLES ===")
for t in tables:
    name = t[0]
    print(f"\nTABLE: {name}")
    try:
        cols = cur.execute(f"PRAGMA table_info({name})").fetchall()
        for col in cols:
            print(f"  col_id={col[0]} name={col[1]} type={col[2]} notnull={col[3]} dflt={col[4]} pk={col[5]}")
        count = cur.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        print(f"  ROW COUNT: {count}")
    except Exception as e:
        print(f"  ERROR: {e}")

conn.close()
