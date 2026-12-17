"""Create synthetic PDF and DOCX fixtures for parser demos; no real data is used."""
from pathlib import Path

import pymupdf
from docx import Document

ROOT = Path(__file__).resolve().parents[1] / "demo_data"

pdf = pymupdf.open()
page = pdf.new_page()
page.insert_textbox((72, 72, 520, 760), "NexusRAG sample PDF\n\nFor HTTP 503 after deployment, check reverse proxy upstream health, service readiness, startup grace period, database pool exhaustion, and failed migrations. Capture request ID, revision, and timestamp before changing a service.")
pdf.save(ROOT / "deployment_checklist.pdf")
pdf.close()

doc = Document()
doc.add_heading("On-call handoff", level=1)
doc.add_paragraph("Before handoff, include the service owner, deployment revision, request ID range, impact window, and safe checks already completed.")
doc.add_heading("Escalation", level=2)
doc.add_paragraph("For a sustained outage, contact the service owner through the approved operations channel. Do not attach passwords, access tokens, or private keys.")
doc.save(ROOT / "oncall_handoff.docx")

print("Wrote synthetic PDF and DOCX fixtures under demo_data/.")
