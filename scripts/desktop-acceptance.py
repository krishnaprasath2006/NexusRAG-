"""Test compiled desktop against a real isolated backend, SQLite and Chromium.

Requires Playwright for Python and a Chromium install. --models also exercises
cached BGE, local Ollama, upload, hybrid search and the source viewer.
No real installation data, credentials or setup URLs are printed.
"""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from playwright.sync_api import sync_playwright
from desktop import ROOT, ui_digest

PYTHON = ROOT / ("backend/.venv/Scripts/python.exe" if os.name == "nt" else "backend/.venv/bin/python")
if not PYTHON.is_file():
    PYTHON = Path(sys.executable)


def check(label, passes):
    if not passes:
        raise AssertionError(label)
    print("PASS", label, flush=True)


def fixture(folder):
    for name in ("scripts", "backend/app", "backend/migrations", "frontend/src", "frontend/dist", "demo_data"):
        shutil.copytree(ROOT / name, folder / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in (".env.example", "backend/pyproject.toml", "backend/alembic.ini", "frontend/index.html",
                 "frontend/vite.config.ts", "frontend/tsconfig.json", "frontend/package.json", "frontend/package-lock.json"):
        shutil.copy(ROOT / name, folder / name)
    (folder / "frontend/dist/sources.sha256").write_text(ui_digest(), encoding="ascii")


@contextmanager
def launch(folder, env, mode):
    # Intercept only the OS browser handoff. No HTTP mocks. The synthetic
    # grant lives in a temporary private directory until consumed by Playwright.
    command = """import pathlib, runpy, webbrowser
def capture(url):
    target = pathlib.Path('launch.tmp')
    target.write_text(url, encoding='utf-8')
    target.replace('launch.url')
    return True
webbrowser.open = capture
runpy.run_path('scripts/desktop.py', run_name='__main__')
"""
    proc = subprocess.Popen([str(PYTHON), "-c", command, mode], cwd=folder, env=env)
    handoff = folder / "launch.url"
    try:
        for _ in range(600):
            if handoff.exists():
                break
            if proc.poll() is not None:
                raise RuntimeError("Desktop exited before opening the browser")
            time.sleep(.1)
        url = handoff.read_text(encoding="utf-8")
        handoff.unlink()
        yield url
    finally:
        if proc.poll() is None:
            try:
                subprocess.run([str(PYTHON), "scripts/desktop.py", "stop"], check=True, cwd=folder, env=env, timeout=30)
                check("graceful desktop shutdown", proc.wait(timeout=15) == 0)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=10)


def run(page, folder, env, models):
    button = lambda name: page.get_by_role("button", name=name, exact=True)
    old_password, new_password = secrets.token_hex(6), secrets.token_hex(3)
    email = "local-owner@example.test"
    new_email = "new-owner@example.test"
    with launch(folder, env, "open") as url:
        page.goto(url)
        page.get_by_text("Create your workspace", exact=True).wait_for()
        check("automatic pairing with no terminal", '#' not in page.url and not page.locator('[name=bootstrap_token]').is_visible())
        page.locator('[name=display_name]').fill("Demo Owner")
        page.locator('[name=email]').fill(email)
        page.locator('[name=password]').fill(old_password)
        button("Create owner account").click()
        page.get_by_text("Start with a knowledge base").wait_for()
        page.get_by_label("Name", exact=True).fill("Engineering Runbooks")
        button("Create knowledge base").click()
        page.locator('[aria-label="Knowledge base"]').wait_for()
        check("first owner and knowledge base", page.request.get(page.url + 'api/v1/auth/me').status == 200)
        duplicate = subprocess.run([str(PYTHON), "scripts/desktop.py", "account"], cwd=folder, env=env,
                                   capture_output=True, timeout=60)
        check("occupied port refuses second instance", duplicate.returncode != 0 and b"is busy" in duplicate.stderr)
        if models:
            button("Documents").click()
            page.locator("#document-input").set_input_files(str(folder / "demo_data/deployment_runbook.md"))
            page.locator(".document-row").filter(has_text="Indexed").first.wait_for(timeout=120000)
            button("Ask the archive").click()
            question = page.get_by_label("Your question")
            question.fill("What should I check first for a 503 after deployment?")
            button("Send question").click()
            page.locator(".citation-inline button").first.wait_for(timeout=180000)
            page.locator(".citation-inline button").first.click()
            check("real upload, answer and source", "upstream" in page.locator(".source-content").inner_text())
            button("Close source").click()
            page.locator(".composer-tools select").select_option("search")
            question.fill("readiness endpoint")
            button("Send question").click()
            page.get_by_text("Closest source passages", exact=False).wait_for()
            check("retrieval-only links", page.locator(".message.assistant").last.locator("button").count() > 0)
        for width in (1280, 768, 390, 320):
            page.set_viewport_size({"width": width, "height": 800})
            for name in ("Overview", "Documents", "Ask the archive", "Incident desk", "Evaluation", "People & access", "Local settings"):
                button(name).click()
                page.wait_for_timeout(110)
                check(f"{name} fits {width}px", page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
        stale = page.context.cookies()
    with launch(folder, env, "account") as url:
        page.context.clear_cookies()
        page.goto(url)
        page.get_by_label("New email").fill(new_email)
        check("owner grant consumed and removed", page.url.endswith("/?account=1"))
        page.get_by_label("New password (6+ characters)", exact=True).fill(new_password)
        page.get_by_label("Confirm password").fill(new_password)
        page.get_by_label("Replace my old owner credentials").check()
        button("Save new account").click()
        page.get_by_text("New owner credentials saved.").wait_for()
        base = url.split("?")[0]
        page.context.add_cookies(stale)
        check("previous session rejected", page.request.get(base+"api/v1/auth/me").status == 401)
        page.context.clear_cookies()
        page.goto(base)
        page.locator('[name=email]').fill(email)
        page.locator('[name=password]').fill(old_password)
        button("Sign in").click()
        page.get_by_text("Email or password is incorrect.").wait_for()
        page.locator('[name=email]').fill(new_email)
        page.locator('[name=password]').fill(new_password)
        button("Sign in").click()
        page.locator('[aria-label="Knowledge base"]').wait_for()
        check("6-character login and preserved knowledge base", "Engineering Runbooks" in page.locator('[aria-label="Knowledge base"]').inner_text())
        button("Sign out").click()
        page.get_by_text("Welcome back", exact=True).wait_for()
        page.get_by_role("link", name="Continue as Guest").click()
        page.locator(".guest-source").first.wait_for()
        check("guest isolation", page.request.get(base + "api/v1/knowledge-bases").status == 401)
        if models:
            button("How long are backups kept?").click()
            button("Ask demo AI").click()
            page.locator(".guest-citation").first.click(timeout=120000)
            check("guest cited answer", "14 days" in page.locator(".guest-preview").inner_text())
    snapshot = next((folder / "data/backups").glob("*.sqlite3"))
    restored = folder / "isolated-restore.db"
    shutil.copy(snapshot, restored)
    from contextlib import closing
    with closing(sqlite3.connect(restored)) as db:
        check("isolated backup restore with previous owner", db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
              and db.execute("SELECT email FROM users").fetchall() == [(email,)])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", action="store_true")
    args = parser.parse_args()
    env = {k: v for k, v in os.environ.items() if k.upper() not in {
        "DATABASE_URL", "UPLOAD_DIR", "FAISS_INDEX_DIR", "NEXUS_SECRET_KEY", "NEXUSRAG_BOOTSTRAP_TOKEN",
        "APP_ENV", "LLM_MODEL", "OLLAMA_BASE_URL", "ENABLE_RERANKER", "ALLOWED_ORIGINS"}}
    env.update(BACKEND_PORT="8055", MODEL_CACHE_DIR=str(ROOT / "data/model-cache"),
               HF_HUB_OFFLINE="1", MODELS_OFFLINE="true", PYTHONUTF8="1")
    with TemporaryDirectory(prefix="NexusRAG test ") as temp, sync_playwright() as driver:
        folder = Path(temp)
        fixture(folder)
        browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None, headless=True)
        try:
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            run(page, folder, env, args.models)
            check("no browser exceptions", not errors)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
