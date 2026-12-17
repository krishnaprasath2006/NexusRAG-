"""Loopback desktop entry point. No HTTP shutdown or reset authority."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import tomllib
import webbrowser
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "frontend"
LOGS = ROOT / "data" / "logs"
RECORD = LOGS / "desktop.json"
sys.path.insert(0, str(ROOT / "backend"))


def ensure_runtime():
    """Install missing or out-of-date direct pins only in this project's venv."""
    config = tomllib.loads((ROOT / "backend/pyproject.toml").read_text(encoding="utf-8"))
    for pin in config["project"]["dependencies"]:
        package, version = pin.split("==")
        if installed(package.partition("[")[0]) != version:
            if Path(sys.prefix).resolve() != (ROOT / "backend/.venv").resolve():
                raise RuntimeError("Use the project virtual environment for installation.")
            print("Installing pinned project dependencies. Internet is needed for first setup.", flush=True)
            subprocess.run([sys.executable, "-m", "pip", "install", "-e", "backend[dev]"], check=True)
            break


def installed(package):
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def ui_digest():
    digest = hashlib.sha256()
    for path in sorted([*(UI / "src").rglob("*"), UI / "package-lock.json", UI / "package.json",
                        UI / "index.html", UI / "vite.config.ts", UI / "tsconfig.json"],
                       key=lambda p: p.relative_to(UI).as_posix()):
        if path.is_file():
            digest.update(path.relative_to(UI).as_posix().encode() + b"\0")
            digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def ensure_ui():
    marker = UI / "dist/sources.sha256"
    digest = ui_digest()
    if (UI / "dist/index.html").is_file() and marker.is_file() and marker.read_text().strip() == digest:
        return
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise RuntimeError("Frontend needs a build. Install Node.js 24 or extract the compiled release ZIP.")
    print("Building the local interface...", flush=True)
    if not (UI / "node_modules/vite/bin/vite.js").is_file():
        subprocess.run([npm, "ci", "--no-audit"], cwd=UI, check=True)
    subprocess.run([npm, "run", "build"], cwd=UI, check=True)
    marker.write_text(digest, encoding="ascii")


def initial_port(default=8000):
    # Probe only for a fresh install. The real bind still happens before any
    # setup link is issued. Never change a configured installation's port.
    for port in (default, 0):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
                return probe.getsockname()[1]
            except OSError:
                if not port:
                    raise RuntimeError("No free local port. Check Windows networking.") from None


def configure_new_install():
    env = ROOT / ".env"
    if env.exists():
        return
    if (ROOT / "data/nexusrag.db").exists() or (ROOT / ".env.recovery").exists():
        raise RuntimeError("Existing installation is missing .env. Restore that file from your private backup.")
    content = (ROOT / ".env.example").read_text(encoding="utf-8")
    if not os.getenv("BACKEND_PORT") and re.search(r"(?m)^BACKEND_PORT=8000$", content):
        port = initial_port()
        if port != 8000:
            print(f"Port 8000 is occupied. Using {port} for this new installation.")
            content = re.sub(r"(?m)^BACKEND_PORT=8000$", f"BACKEND_PORT={port}", content)
    for name in ("NEXUS_SECRET_KEY", "NEXUSRAG_BOOTSTRAP_TOKEN"):
        content = re.sub(rf"(?m)^{name}=.*$", name + "=" + secrets.token_urlsafe(48), content)
    with env.open("x", encoding="utf-8") as output:
        output.write(content)


def ensure_schema(settings):
    from sqlalchemy.engine import make_url
    from app.db.migration_state import expected_revision
    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise RuntimeError("Desktop mode requires a file-based SQLite database.")
    path = Path(url.database).resolve()
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='alembic_version'").fetchone():
                if db.execute("SELECT version_num FROM alembic_version").fetchall() == [(expected_revision(),)]:
                    return
            elif db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                raise RuntimeError("Unrecognized database. No migration performed. Check DATABASE_URL.")
    print("Preparing the local database. Existing databases are backed up before migration.", flush=True)
    subprocess.run([sys.executable, "scripts/backup-and-migrate.py"], check=True)


def request_stop():
    # File permissions on the installation authorize this signal. Never kill by PID or port.
    if not RECORD.is_file():
        print("No desktop launcher record in this folder.")
        return
    marker = json.loads(RECORD.read_text(encoding="utf-8"))
    nonce = marker["instance"]
    if not re.fullmatch("[0-9a-f]{32}", nonce):
        raise RuntimeError("Invalid launcher record. No process was changed.")
    stop = LOGS / (nonce + ".stop")
    stop.touch()
    try:
        for _ in range(200):
            if not RECORD.exists() or json.loads(RECORD.read_text(encoding="utf-8"))["instance"] != nonce:
                print("NexusRAG desktop server stopped.")
                return
            time.sleep(.1)
        raise RuntimeError("Shutdown not confirmed. Check the original server window. No process was killed.")
    finally:
        stop.unlink(missing_ok=True)


def launch_url(mode, base):
    from sqlalchemy import select
    from app.db.models import User
    from app.db.session import SessionLocal
    from app.core.config import settings
    from app.core.pairing import owner_setup_code
    from app.api.local_launch import issue_launch_grant

    with SessionLocal() as db:
        if not db.scalar(select(User.id).limit(1)):
            code = owner_setup_code(settings.nexusrag_bootstrap_token)
            if not code:
                raise RuntimeError("First setup requires a valid local bootstrap secret.")
            return base + "#setup=" + code
        if mode in {"account", "workspace"}:
            owners = db.scalars(select(User).where(User.role == "admin", User.is_active.is_(True)).limit(2)).all()
            if len(owners) != 1:
                raise RuntimeError("Expected one active owner. No account was changed.")
            return base + "?desktop=1#workspace=" + issue_launch_grant(owners[0])
    return base


def run_server(mode, settings, port):
    import uvicorn
    base = f"http://127.0.0.1:{port}/"
    instance = secrets.token_hex(16)
    stop = LOGS / (instance + ".stop")
    # Bind before any schema operation. A failed bind never sends a grant to another app.
    with socket.socket() as listener:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", port))
            listener.listen()
        except OSError as exc:
            raise RuntimeError(f"Port {port} is busy. Close the previous NexusRAG window or use "
                               "Stop-NexusRAG.cmd in its folder. No other process was stopped.") from exc
        if mode in {"open", "account"}:
            ensure_ui()
            ensure_schema(settings)
        server = uvicorn.Server(uvicorn.Config("app.main:app", host="127.0.0.1", port=port,
                                               workers=1, proxy_headers=False, access_log=False))
        LOGS.mkdir(parents=True, exist_ok=True)
        finished = threading.Event()
        errors = []

        def supervise():
            while not server.started:
                if finished.wait(.1):
                    return
            try:
                tmp = LOGS / (instance + ".tmp")
                tmp.write_text(json.dumps({"instance": instance, "pid": os.getpid(), "port": port, "mode": mode}),
                               encoding="utf-8")
                tmp.replace(RECORD)
                print(f"NexusRAG ready at {base}  Keep this window open. Press Ctrl+C to stop.", flush=True)
                if mode != "release":
                    url = launch_url(mode, base)
                    if not webbrowser.open(url):
                        raise RuntimeError("Browser did not open. Check the default browser and retry.")
                while not finished.wait(.25):
                    if stop.exists():
                        server.should_exit = True
                        return
            except Exception as exc:
                errors.append(exc)
                server.should_exit = True

        thread = threading.Thread(target=supervise, daemon=True)
        thread.start()
        try:
            server.run(sockets=[listener])
        finally:
            finished.set()
            thread.join(timeout=3)
            if RECORD.is_file() and json.loads(RECORD.read_text(encoding="utf-8")).get("instance") == instance:
                RECORD.unlink(missing_ok=True)
            stop.unlink(missing_ok=True)
        if errors:
            raise errors[0]
        if not server.started:
            raise RuntimeError("The server did not start. Review the startup messages above.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["open", "account", "release", "workspace", "stop", "models"])
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.mode == "stop":
        return request_stop()
    if args.mode in {"open", "account", "models"}:
        ensure_runtime()
        configure_new_install()
    if args.mode == "models":
        return subprocess.run([sys.executable, "scripts/download-models.py", "--ollama"], check=True)
    os.environ.update(SERVE_FRONTEND="true", MODELS_OFFLINE="true", HF_HUB_OFFLINE="1",
                      LOCAL_WORKSPACE_LAUNCH=str(args.mode in {"account", "workspace"}),
                      OWNER_SETUP_ON_LAUNCH=str(args.mode == "account"))
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    from app.core.config import settings
    settings.validate_secrets()
    if settings.app_env == "production":
        raise RuntimeError("HTTPS-only production cookies cannot run on the local HTTP launcher.")
    run_server(args.mode, settings, settings.backend_port)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as error:
        # Never print settings validation data, command lines containing tokens or launch grants.
        detail = str(error) if type(error) is RuntimeError else f"{type(error).__name__}. Check the preceding output and project folder permissions."
        print(f"NexusRAG stopped: {detail}", file=sys.stderr, flush=True)
        raise SystemExit(1)
