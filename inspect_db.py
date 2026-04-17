import sqlite3
import os

DB_PATH = "backend/field_data.db"
if not os.path.exists(DB_PATH):
    # Try current directory
    DB_PATH = "field_data.db"

print(f"--- FieldOS Database Inspector ---")
print(f"Database: {DB_PATH}")

if not os.path.exists(DB_PATH):
    print("❌ Database file not found.")
    exit(1)

conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

# 1. Check Tables
cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
tables = [t[0] for t in cursor.fetchall()]
print(f"Tables found: {', '.join(tables)}")

# 2. Check Schema for 'scans'
if 'scans' in tables:
    print("\n--- 'scans' Table Schema ---")
    cursor.execute("PRAGMA table_info(scans);")
    for col in cursor.fetchall():
        print(f"  {col[1]} ({col[2]})")
else:
    print("\n❌ Table 'scans' is missing.")

# 3. Check Schema for 'sessions'
if 'sessions' in tables:
    print("\n--- 'sessions' Table Schema ---")
    cursor.execute("PRAGMA table_info(sessions);")
    for col in cursor.fetchall():
        print(f"  {col[1]} ({col[2]})")
else:
    print("\n❌ Table 'sessions' is missing.")

# 4. Check for test users
if 'users' in tables:
    print("\n--- Recent Users ---")
    cursor.execute("SELECT id, username, full_name FROM users LIMIT 5;")
    for row in cursor.fetchall():
        print(f"  {row[1]} (ID: {row[0]})")

conn.close()
