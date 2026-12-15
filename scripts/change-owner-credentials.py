"""Replace the sole existing owner's credentials locally, after a verified backup."""
import getpass
import os
from pathlib import Path
import runpy
import socket
import sys
import warnings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def ensure_stopped(port: int):
    for host in ("127.0.0.1", "::1"):
        try:
            with socket.create_connection((host, port), timeout=0.4):
                raise RuntimeError("Stop NexusRAG and any service on its backend port before changing credentials.")
        except OSError:
            continue


def main():
    os.chdir(ROOT)
    if not sys.stdin.isatty():
        raise RuntimeError("Run interactively in your own PowerShell terminal.")
    from sqlalchemy.engine import make_url
    from app.core.config import settings
    from app.core.owner_credentials import rotate_owner_credentials
    from app.db.migration_state import schema_status
    from app.db.session import SessionLocal

    ensure_stopped(settings.backend_port)
    settings.validate_secrets()
    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise RuntimeError("A file-based SQLite installation is required.")
    database = Path(url.database).resolve()
    if not database.is_file():
        raise RuntimeError("Existing database not found. No changes made.")
    with SessionLocal() as db:
        if not schema_status(db)[0]:
            raise RuntimeError("Run scripts/backup-and-migrate.py first.")
    email = input("New owner email: ").strip()
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("New password (12+ characters): ")
        confirm = getpass.getpass("Confirm new password: ")
    if password != confirm:
        raise ValueError("Passwords do not match. No changes made.")
    if input("Replace existing owner credentials and sign out old sessions? Type YES: ").strip() != "YES":
        print("Cancelled. No credentials changed.")
        return
    ensure_stopped(settings.backend_port)
    backup_database = runpy.run_path(str(ROOT / "scripts" / "backup-and-migrate.py"))["backup_database"]
    backup = backup_database(database, ROOT / "data" / "backups")
    print(f"Verified SQLite backup: {backup}", flush=True)
    ensure_stopped(settings.backend_port)
    with SessionLocal() as db:
        rotate_owner_credentials(db, email, password)
    print("Owner credentials replaced. Existing account ID and workspace data preserved.")
    print("Old sessions and pending recovery codes are invalid. Start scripts/start-release.ps1 to test sign-in.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError) as exc:
        # The utility's validation messages do not contain entered credentials.
        # Database and password-library exceptions are intentionally not printed.
        print("Credential change stopped. " + str(exc) if type(exc) in (ValueError, RuntimeError)
              else "Credential change stopped. Check the local configuration.", file=sys.stderr)
        raise SystemExit(1)
    except (Exception, KeyboardInterrupt):
        print("Credential change stopped. Check the local configuration or retry in an interactive terminal.", file=sys.stderr)
        raise SystemExit(1)
