"""Print the local first-owner code without exposing the underlying long secret."""
from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.pairing import owner_setup_code


def read_secret() -> str:
    if os.getenv("NEXUSRAG_BOOTSTRAP_TOKEN"):
        return os.environ["NEXUSRAG_BOOTSTRAP_TOKEN"]
    env_file = ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("NEXUSRAG_BOOTSTRAP_TOKEN="):
                return line.partition("=")[2].strip().strip("'\"")
    return ""


if __name__ == "__main__":
    code = owner_setup_code(read_secret())
    if not code:
        print("No valid setup secret. Only on a NEW install, run .\\scripts\\new-secrets.ps1.", file=sys.stderr)
        raise SystemExit(1)
    print(f"First-owner setup code (local machine only): {code}")
    print("Enter this code in the browser. It is unusable after the first owner is created.")
