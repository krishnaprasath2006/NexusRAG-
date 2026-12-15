"""One-time Gmail SMTP setup, run locally. Never prints the app password."""
import getpass
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
target = ROOT / ".env.recovery"
if target.exists():
    raise SystemExit("Email settings already exist in .env.recovery. Edit that private file locally; it has not been overwritten.")
email = input("Gmail sender address: ").strip()
if not re.fullmatch(r"[A-Za-z0-9._%+\-]+@gmail\.com", email, re.I):
    raise SystemExit("Enter a Gmail address. For other providers see docs/PASSWORD_RECOVERY.md.")
password = getpass.getpass("Google app password (16 characters): ").replace(" ", "")
if not re.fullmatch(r"[A-Za-z0-9]{16}", password):
    raise SystemExit("Enter the 16-character app password, not your normal Google password.")
config = {"SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "465", "SMTP_SECURITY": "ssl",
          "SMTP_USERNAME": email, "SMTP_PASSWORD": password, "SMTP_FROM": email}
with target.open("x", encoding="utf-8") as output:
    for key, value in config.items():
        output.write(f"{key}={json.dumps(value)}\n")
print("Private recovery configuration saved. Restart NexusRAG and test Forgot password.")
print("Keep .env.recovery private. Do not commit or share it.")
