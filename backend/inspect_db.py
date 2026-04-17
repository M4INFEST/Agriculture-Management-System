import sqlite3
import os

db_paths = ["fieldos.db", "field_data.db"]

for db_path in db_paths:
    if os.path.exists(db_path):
        print(f"--- Checking {db_path} ---")
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # Check for users table
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users';")
            if cursor.fetchone():
                cursor.execute("SELECT * FROM users")
                rows = cursor.fetchall()
                print(f"Found {len(rows)} users in {db_path}")
                for row in rows:
                    print(dict(row))
            else:
                print(f"No users table in {db_path}")
            
            conn.close()
        except Exception as e:
            print(f"Error checking {db_path}: {e}")
    else:
        print(f"{db_path} does not exist")
