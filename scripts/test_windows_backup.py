"""Windows-specific SQLite handle regression; standard library only."""
from contextlib import closing
import importlib.util
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest


def load_backup_module():
    script = Path(__file__).resolve().parent / "backup-and-migrate.py"
    spec = importlib.util.spec_from_file_location("backup_and_migrate", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BackupWindowsLockTest(unittest.TestCase):
    def test_backup_wal_then_rename_without_locked_file(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "source.db"
            with closing(sqlite3.connect(source)) as connection:
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute("PRAGMA wal_autocheckpoint=0")
                connection.execute("CREATE TABLE important (value TEXT)")
                connection.execute("INSERT INTO important VALUES ('uncheckpointed WAL')")
                connection.commit()
                snapshot = load_backup_module().backup_database(source, folder / "backups")
                self.assertTrue(snapshot.exists())
                with closing(sqlite3.connect(snapshot)) as restored:
                    self.assertEqual(
                        restored.execute("SELECT value FROM important").fetchone()[0],
                        "uncheckpointed WAL",
                    )
                # On Windows this fails if any SQLite handle is still open.
                snapshot.unlink()
                self.assertFalse(snapshot.exists())
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM important").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
