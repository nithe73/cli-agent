import sqlite3
from typing import Optional

class SimpleRecordManager:
    """Simple SQLite-based record manager for tracking document versions."""
    
    def __init__(self, db_path: str):
        """Initialize the record manager with a SQLite database.
        
        Args:
            db_path: Path to the SQLite database file
        """
        self.db_path = db_path
        self._init_db()
    
    def _init_db(self):
        """Initialize the SQLite database with required tables."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS records (
                id TEXT PRIMARY KEY,
                content_hash TEXT NOT NULL,
                timestamp REAL NOT NULL
            )
        """)
        conn.commit()
        conn.close()
    
    def get_hash(self, record_id: str) -> Optional[str]:
        """Retrieve the stored content hash for a record.
        
        Args:
            record_id: The unique identifier of the record
            
        Returns:
            The stored content hash or None if record doesn't exist
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT content_hash FROM records WHERE id = ?", (record_id,))
        result = cursor.fetchone()
        conn.close()
        return result[0] if result else None
    
    def update_record(self, record_id: str, content_hash: str):
        """Update or insert a record with its content hash.
        
        Args:
            record_id: The unique identifier of the record
            content_hash: The hash of the record's content
        """
        import time
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR REPLACE INTO records (id, content_hash, timestamp) VALUES (?, ?, ?)",
            (record_id, content_hash, time.time())
        )
        conn.commit()
        conn.close()
    
    def delete_record(self, record_id: str):
        """Delete a record from the database.
        
        Args:
            record_id: The unique identifier of the record to delete
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM records WHERE id = ?", (record_id,))
        conn.commit()
        conn.close()

