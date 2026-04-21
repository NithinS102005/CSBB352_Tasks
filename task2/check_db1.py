import sqlite3
try:
    conn = sqlite3.connect('chat.db')
    cursor = conn.cursor()
    cursor.execute('PRAGMA table_info(messages)')
    cols = [r[1] for r in cursor.fetchall()]
    print(f"Columns: {cols}")
    
    cursor.execute('SELECT COUNT(*) FROM messages WHERE image IS NOT NULL')
    print(f"Images in DB: {cursor.fetchone()[0]}")
    conn.close()
except Exception as e:
    print(f"Error: {e}")
