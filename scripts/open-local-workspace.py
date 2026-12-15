"""Run the compiled application and open a one-time local owner workspace URL."""
import argparse
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import uvicorn
from sqlalchemy import select
from app.core.config import settings
from app.db.session import SessionLocal
from app.db.models import User
from app.api.local_launch import issue_launch_grant


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=settings.backend_port)
    args = parser.parse_args()
    if not settings.local_workspace_launch or not settings.serve_frontend or settings.app_env == "production":
        raise SystemExit("Use scripts/start-workspace.ps1 to enable explicit local desktop mode.")
    config = uvicorn.Config("app.main:app", host="127.0.0.1", port=args.port, workers=1, proxy_headers=False)
    server = uvicorn.Server(config)
    url = f"http://127.0.0.1:{args.port}/"

    def open_when_ready():
        deadline = time.monotonic() + 90
        while not server.started and not server.should_exit and time.monotonic() < deadline:
            time.sleep(.1)
        if not server.started:
            return
        try:
            with SessionLocal() as db:
                owners = db.scalars(select(User).where(User.role == "admin", User.is_active.is_(True)).limit(2)).all()
                if len(owners) == 1:
                    grant = issue_launch_grant(owners[0])
                else:
                    print("Local launch requires exactly one active owner. Use the normal setup or sign-in screen.", flush=True)
                    webbrowser.open(url)
                    return
            if not webbrowser.open(url + "#workspace=" + grant):
                print("Could not open the default browser. Restart the launcher after checking browser settings.", flush=True)
            else:
                print("Opened local workspace in your browser. No email or password required.", flush=True)
        except Exception:
            print("Unable to open the local workspace. Check database readiness and restart the launcher.", flush=True)

    threading.Thread(target=open_when_ready, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
