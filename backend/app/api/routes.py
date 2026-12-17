import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from statistics import median
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.access import require_document, require_kb, visible_document_filter
from app.core.config import settings
from app.core.pairing import owner_setup_code, setup_allowed, record_setup_failure, clear_setup_failures
from app.core.security import (
    COOKIE_NAME,
    CSRF_COOKIE,
    clear_login_failures,
    csrf_token,
    get_current_user,
    hash_password,
    issue_token,
    login_allowed,
    record_login_failure,
    verify_csrf,
    verify_password,
    revoke_session,
)
from app.db.models import (
    AuditEvent,
    ChatSession,
    Chunk,
    Document,
    DocumentVersion,
    EvaluationRun,
    IngestionJob,
    KnowledgeBase,
    KnowledgeBaseMembership,
    Message,
    MessageCitation,
    User,
)
from app.db.session import get_db
from app.db.migration_state import schema_status
from app.ingestion.worker import wake_worker
from app.rag.service import answer_query
from app.retrieval.search import search_evidence
from app.retrieval.lifecycle import invalidate_chunks
from app.schemas import AdminUserCreate, BootstrapRequest, ChatMessageCreate, ChatSessionCreate, EvaluationRequest, IncidentRequest, KnowledgeBaseCreate, LoginRequest, MemberAdd, SearchRequest

router = APIRouter(prefix="/api/v1")
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".md", ".txt", ".csv"}


def audit(db: Session, user_id: str | None, action: str, target_type: str, target_id: str | None = None, success: bool = True) -> None:
    db.add(AuditEvent(actor_id=user_id, action=action, target_type=target_type, target_id=target_id, success=success))


def set_auth_cookies(response, user: User) -> None:
    secure = settings.app_env == "production"
    response.set_cookie(COOKIE_NAME, issue_token(user), httponly=True, secure=secure, samesite="strict", max_age=1800, path="/")


def user_public(user: User) -> dict:
    return {"id": user.id, "email": user.email, "display_name": user.display_name, "role": user.role}


def _sanitize_filename(filename: str) -> str:
    name = PureWindowsPath(filename or "").name
    name = Path(name).name
    name = re.sub(r"[^\w. ()-]", "_", name, flags=re.UNICODE).strip(" .")
    if not name or name in {".", ".."}:
        raise HTTPException(status_code=400, detail={"code": "invalid_filename", "message": "Choose a file with a valid name."})
    return name[:180]


def _validate_file(name: str, data: bytes) -> str:
    extension = Path(name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail={"code": "unsupported_file", "message": "Use a PDF, DOCX, Markdown, text, or CSV file."})
    if not data:
        raise HTTPException(status_code=400, detail={"code": "empty_file", "message": "The uploaded file is empty."})
    if extension == ".pdf" and not data.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail={"code": "invalid_file_signature", "message": "This file is not a readable PDF."})
    if extension == ".docx":
        try:
            import io

            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                members = archive.infolist()
                if "word/document.xml" not in archive.namelist() or sum(item.file_size for item in members) > 100 * 1024 * 1024:
                    raise ValueError
        except (zipfile.BadZipFile, ValueError):
            raise HTTPException(status_code=415, detail={"code": "invalid_file_signature", "message": "This file is not a valid DOCX document."}) from None
    if extension in {".txt", ".md", ".csv"} and b"\x00" in data[:8192]:
        raise HTTPException(status_code=415, detail={"code": "invalid_file_signature", "message": "Binary files are not accepted as text documents."})
    return extension


@router.get("/auth/status")
def auth_status(db: Session = Depends(get_db)):
    return {"needs_bootstrap": db.scalar(select(User.id).limit(1)) is None}


@router.get("/auth/csrf")
def get_csrf(request: Request):
    token = request.cookies.get(CSRF_COOKIE) or csrf_token()
    request.state.csrf = token
    from fastapi.responses import JSONResponse

    response = JSONResponse({"csrf_token": token})
    response.set_cookie(CSRF_COOKIE, token, httponly=False, secure=settings.app_env == "production", samesite="strict", max_age=1800, path="/")
    return response


@router.post("/auth/bootstrap", status_code=201)
def bootstrap(payload: BootstrapRequest, request: Request, db: Session = Depends(get_db)):
    verify_csrf(request)
    if request.client and request.client.host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(status_code=403, detail={"code": "local_setup_only", "message": "Set up the owner on this computer."})
    if db.scalar(select(User.id).limit(1)) is not None:
        raise HTTPException(status_code=409, detail={"code": "already_initialized", "message": "This install already has an owner."})
    short_code = owner_setup_code(settings.nexusrag_bootstrap_token)
    if short_code is None:
        raise HTTPException(status_code=503, detail={"code": "bootstrap_not_configured", "message": "On a new install, run scripts/new-secrets.ps1 then restart."})
    if not setup_allowed(request):
        raise HTTPException(status_code=429, detail={"code": "setup_rate_limited", "message": "Too many incorrect codes. Try again in 15 minutes."})
    supplied = payload.bootstrap_token.strip()
    safe_equal = __import__("secrets").compare_digest
    is_code = safe_equal(supplied.upper().replace("-", "").replace(" ", "").encode("utf-8"), short_code.replace("-", "").encode("ascii"))
    is_legacy = safe_equal(supplied.encode("utf-8"), settings.nexusrag_bootstrap_token.encode("utf-8"))
    if not (is_code or is_legacy):
        record_setup_failure(request)
        raise HTTPException(status_code=403, detail={"code": "invalid_bootstrap_token", "message": "Incorrect code. Run scripts/show-setup-code.ps1 in PowerShell."})
    # Two valid first-run tabs must not both create installation owners.
    db.rollback()
    db.execute(text("BEGIN IMMEDIATE"))
    if db.scalar(select(User.id).limit(1)) is not None:
        db.rollback()
        raise HTTPException(409, detail={"code": "already_initialized", "message": "This install already has an owner."})
    clear_setup_failures(request)
    user = User(email=payload.email, password_hash=hash_password(payload.password), display_name=payload.display_name.strip(), role="admin")
    db.add(user)
    audit(db, None, "install.bootstrap", "user")
    db.commit()
    db.refresh(user)
    from fastapi.responses import JSONResponse

    response = JSONResponse({"user": user_public(user)}, status_code=201)
    set_auth_cookies(response, user)
    return response


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    verify_csrf(request)
    if not login_allowed(request):
        raise HTTPException(status_code=429, detail={"code": "login_rate_limited", "message": "Too many attempts. Wait 15 minutes and try again."})
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        record_login_failure(request)
        audit(db, user.id if user else None, "auth.login", "user", user.id if user else None, False)
        db.commit()
        raise HTTPException(status_code=401, detail={"code": "invalid_credentials", "message": "Email or password is incorrect."})
    clear_login_failures(request)
    audit(db, user.id, "auth.login", "user", user.id)
    db.commit()
    from fastapi.responses import JSONResponse

    response = JSONResponse({"user": user_public(user)})
    set_auth_cookies(response, user)
    return response


@router.post("/auth/logout")
def logout(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    revoke_session(request, db)
    audit(db, user.id, "auth.logout", "user", user.id)
    db.commit()
    from fastapi.responses import JSONResponse

    response = JSONResponse({"signed_out": True})
    response.delete_cookie(COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return response


@router.post("/auth/refresh")
def refresh(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    revoke_session(request, db)
    db.commit()
    from fastapi.responses import JSONResponse

    response = JSONResponse({"user": user_public(user)})
    set_auth_cookies(response, user)
    return response


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"user": user_public(user)}


@router.get("/knowledge-bases")
def list_knowledge_bases(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "admin":
        bases = db.scalars(select(KnowledgeBase).order_by(KnowledgeBase.updated_at.desc())).all()
    else:
        bases = db.scalars(
            select(KnowledgeBase).join(KnowledgeBaseMembership).where(KnowledgeBaseMembership.user_id == user.id).order_by(KnowledgeBase.updated_at.desc())
        ).all()
    return [{"id": kb.id, "name": kb.name, "description": kb.description, "role": "owner" if kb.owner_id == user.id or user.role == "admin" else db.scalar(select(KnowledgeBaseMembership.role).where(KnowledgeBaseMembership.kb_id == kb.id, KnowledgeBaseMembership.user_id == user.id))} for kb in bases]


@router.post("/knowledge-bases", status_code=201)
def create_knowledge_base(payload: KnowledgeBaseCreate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    kb = KnowledgeBase(name=payload.name.strip(), description=payload.description.strip(), owner_id=user.id)
    db.add(kb)
    db.flush()
    db.add(KnowledgeBaseMembership(kb_id=kb.id, user_id=user.id, role="owner"))
    audit(db, user.id, "knowledge_base.create", "knowledge_base", kb.id)
    db.commit()
    db.refresh(kb)
    return {"id": kb.id, "name": kb.name, "description": kb.description, "role": "owner"}


@router.get("/knowledge-bases/{kb_id}")
def get_knowledge_base(kb_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_kb(db, kb_id, user)
    kb = db.get(KnowledgeBase, kb_id)
    return {"id": kb.id, "name": kb.name, "description": kb.description, "role": "owner" if kb.owner_id == user.id or user.role == "admin" else db.scalar(select(KnowledgeBaseMembership.role).where(KnowledgeBaseMembership.kb_id == kb.id, KnowledgeBaseMembership.user_id == user.id))}


@router.get("/knowledge-bases/{kb_id}/members")
def list_members(kb_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    role = require_kb(db, kb_id, user)
    if role != "owner":
        raise HTTPException(status_code=403, detail={"code": "owner_required", "message": "Only a knowledge-base owner can manage members."})
    rows = db.execute(select(KnowledgeBaseMembership, User).join(User, User.id == KnowledgeBaseMembership.user_id).where(KnowledgeBaseMembership.kb_id == kb_id)).all()
    return [{"user_id": member.user_id, "email": account.email, "display_name": account.display_name, "role": member.role} for member, account in rows]


@router.patch("/knowledge-bases/{kb_id}")
def rename_knowledge_base(kb_id: str, payload: KnowledgeBaseCreate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    if require_kb(db, kb_id, user) != "owner":
        raise HTTPException(403, detail={"code": "owner_required", "message": "Only an owner can change this knowledge base."})
    kb = db.get(KnowledgeBase, kb_id)
    kb.name, kb.description = payload.name, payload.description.strip()
    audit(db, user.id, "knowledge_base.rename", "knowledge_base", kb_id)
    db.commit()
    return {"id": kb.id, "name": kb.name, "description": kb.description, "role": "owner"}


@router.delete("/knowledge-bases/{kb_id}", status_code=204)
def delete_knowledge_base(kb_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    if require_kb(db, kb_id, user) != "owner":
        raise HTTPException(403, detail={"code": "owner_required", "message": "Only an owner can delete this knowledge base."})
    versions = db.execute(select(DocumentVersion.file_path, DocumentVersion.id).join(Document).where(Document.kb_id == kb_id)).all()
    chunks = list(db.scalars(select(Chunk.id).where(Chunk.document_version_id.in_([row.id for row in versions]))))
    invalidate_chunks(db, chunks)
    db.delete(db.get(KnowledgeBase, kb_id))
    audit(db, user.id, "knowledge_base.delete", "knowledge_base", kb_id)
    db.commit()
    for row in versions:
        Path(row.file_path).unlink(missing_ok=True)
    for path in settings.faiss_index_dir.glob(f"{kb_id}.*.index"):
        path.unlink(missing_ok=True)


@router.delete("/knowledge-bases/{kb_id}/members/{user_id}", status_code=204)
def remove_member(kb_id: str, user_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    if require_kb(db, kb_id, user) != "owner":
        raise HTTPException(403, detail={"code": "owner_required", "message": "Only an owner can remove members."})
    member = db.scalar(select(KnowledgeBaseMembership).where(KnowledgeBaseMembership.kb_id == kb_id, KnowledgeBaseMembership.user_id == user_id))
    if member is None or member.role == "owner":
        raise HTTPException(409, detail={"code": "member_not_removable", "message": "The owner cannot be removed; choose an existing editor or viewer."})
    db.delete(member)
    audit(db, user.id, "knowledge_base.member.remove", "user", user_id)
    db.commit()


@router.post("/knowledge-bases/{kb_id}/members", status_code=201)
def add_member(kb_id: str, payload: MemberAdd, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    role = require_kb(db, kb_id, user, write=True)
    if role != "owner":
        raise HTTPException(status_code=403, detail={"code": "owner_required", "message": "Only a knowledge-base owner can manage members."})
    target = db.scalar(select(User).where(User.email == payload.email))
    if not target:
        raise HTTPException(status_code=404, detail={"code": "user_not_found", "message": "Create the user from the owner page before adding them."})
    if db.scalar(select(KnowledgeBaseMembership.id).where(KnowledgeBaseMembership.kb_id == kb_id, KnowledgeBaseMembership.user_id == target.id)):
        raise HTTPException(status_code=409, detail={"code": "already_member", "message": "This user already belongs to the knowledge base."})
    member = KnowledgeBaseMembership(kb_id=kb_id, user_id=target.id, role=payload.role)
    db.add(member)
    audit(db, user.id, "knowledge_base.member.add", "user", target.id)
    db.commit()
    return {"user_id": target.id, "email": target.email, "role": member.role}


@router.post("/knowledge-bases/{kb_id}/documents", status_code=202)
async def upload_document(
    kb_id: str,
    request: Request,
    file: UploadFile = File(...),
    visibility: str = Form("kb"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_csrf(request)
    require_kb(db, kb_id, user, write=True)
    if visibility not in {"kb", "private"}:
        raise HTTPException(status_code=422, detail={"code": "invalid_visibility", "message": "Choose knowledge base or private visibility."})
    filename = _sanitize_filename(file.filename or "")
    size_limit = settings.max_upload_mb * 1024 * 1024
    parts = []
    size = 0
    while True:
        block = await file.read(1024 * 1024)
        if not block:
            break
        size += len(block)
        if size > size_limit:
            raise HTTPException(status_code=413, detail={"code": "file_too_large", "message": f"Files must be {settings.max_upload_mb} MB or smaller."})
        parts.append(block)
    data = b"".join(parts)
    extension = _validate_file(filename, data)
    digest = hashlib.sha256(data).hexdigest()
    duplicate = db.scalar(
        select(Document).where(
            Document.kb_id == kb_id,
            Document.sha256 == digest,
            visible_document_filter(user.id, user.role == "admin"),
        )
    )
    if duplicate:
        job = db.scalar(select(IngestionJob).join(DocumentVersion).where(DocumentVersion.document_id == duplicate.id).order_by(IngestionJob.created_at.desc()))
        return {"document_id": duplicate.id, "job_id": job.id if job else None, "status": "duplicate", "message": "This file is already in the knowledge base."}
    count = db.scalar(select(func.count(Document.id)).where(Document.kb_id == kb_id)) or 0
    if count >= settings.max_files_per_kb:
        raise HTTPException(status_code=413, detail={"code": "knowledge_base_limit", "message": f"This knowledge base has reached its {settings.max_files_per_kb} file limit."})

    document_id = str(uuid4())
    version_id = str(uuid4())
    job_id = str(uuid4())
    destination = settings.upload_dir / kb_id / f"{document_id}.v1{extension}"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    content_type = {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".md": "text/markdown",
        ".txt": "text/plain",
        ".csv": "text/csv",
    }[extension]
    document = Document(
        id=document_id,
        kb_id=kb_id,
        original_filename=filename,
        mime_type=content_type,
        sha256=digest,
        uploaded_by=user.id,
        visibility=visibility,
        current_version=1,
        status="queued",
    )
    version = DocumentVersion(id=version_id, document_id=document_id, version=1, file_path=str(destination.resolve()), status="queued")
    job = IngestionJob(id=job_id, document_version_id=version_id, requested_by=user.id, state="queued")
    db.add_all([document, version, job])
    audit(db, user.id, "document.upload", "document", document_id)
    db.commit()
    wake_worker()
    return {"document_id": document_id, "job_id": job_id, "status": "queued", "filename": filename}


@router.get("/knowledge-bases/{kb_id}/documents")
def list_documents(kb_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_kb(db, kb_id, user)
    rows = db.execute(
        select(Document, func.count(Chunk.id))
        .outerjoin(DocumentVersion, (DocumentVersion.document_id == Document.id) & (DocumentVersion.version == Document.current_version))
        .outerjoin(Chunk, Chunk.document_version_id == DocumentVersion.id)
        .where(Document.kb_id == kb_id, visible_document_filter(user.id, user.role == "admin"))
        .group_by(Document.id)
        .order_by(Document.created_at.desc())
    ).all()
    return [
        {
            "id": document.id,
            "filename": document.original_filename,
            "status": document.status,
            "visibility": document.visibility,
            "version": document.current_version,
            "chunk_count": chunk_count,
            "created_at": document.created_at.isoformat(),
        }
        for document, chunk_count in rows
    ]


@router.get("/documents/{document_id}")
def get_document(document_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    document, _ = require_document(db, document_id, user)
    return {"id": document.id, "filename": document.original_filename, "status": document.status, "visibility": document.visibility, "version": document.current_version}


@router.get("/documents/{document_id}/source")
def get_source(document_id: str, chunk_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    document, _ = require_document(db, document_id, user)
    row = db.execute(
        select(Chunk, DocumentVersion)
        .join(DocumentVersion, Chunk.document_version_id == DocumentVersion.id)
        .where(
            DocumentVersion.document_id == document_id,
            DocumentVersion.version == document.current_version,
            *([Chunk.id == chunk_id] if chunk_id else []),
        )
        .order_by(Chunk.ordinal)
        .limit(1)
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail={"code": "source_removed", "message": "This source was removed or replaced."})
    chunk, version = row
    source_text = chunk.text
    if chunk.page_number:
        try:
            import pymupdf

            with pymupdf.open(version.file_path) as pdf:
                if 0 < chunk.page_number <= pdf.page_count:
                    source_text = pdf[chunk.page_number - 1].get_text("text").strip() or chunk.text
        except Exception:
            source_text = chunk.text
    return {
        "document_id": document.id,
        "filename": document.original_filename,
        "chunk_id": chunk.id,
        "page": chunk.page_number,
        "section": chunk.section,
        "row": chunk.source_row,
        "source_text": source_text,
        "highlight": chunk.text,
    }


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    document, _role = require_document(db, document_id, user, write=True)
    kb_id = document.kb_id
    paths = db.scalars(select(DocumentVersion.file_path).where(DocumentVersion.document_id == document_id)).all()
    chunk_ids = db.scalars(select(Chunk.id).join(DocumentVersion).where(DocumentVersion.document_id == document_id)).all()
    if chunk_ids:
        invalidate_chunks(db, chunk_ids)
    audit(db, user.id, "document.delete", "document", document.id)
    db.delete(document)
    db.commit()
    for path in paths:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass
    from app.retrieval.index import rebuild_index

    try:
        rebuild_index(db, kb_id)
    except (ImportError, OSError, RuntimeError):
        # The database and FTS changes have committed; dense search can use its ACL-filtered SQL fallback.
        pass
    return None


@router.post("/documents/{document_id}/reindex", status_code=202)
def reindex_document(document_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    document, _ = require_document(db, document_id, user, write=True)
    current = db.scalar(select(DocumentVersion).where(DocumentVersion.document_id == document_id, DocumentVersion.version == document.current_version))
    if current is None or not Path(current.file_path).is_file():
        raise HTTPException(status_code=404, detail={"code": "original_missing", "message": "The original file is missing; upload it again to rebuild the index."})
    active_job = db.scalar(
        select(IngestionJob)
        .join(DocumentVersion)
        .where(DocumentVersion.document_id == document_id, IngestionJob.state.in_(["queued", "running"]))
        .order_by(IngestionJob.created_at.desc())
    )
    if active_job:
        return {"document_id": document.id, "job_id": active_job.id, "status": active_job.state}
    version_num = (db.scalar(select(func.max(DocumentVersion.version)).where(DocumentVersion.document_id == document_id)) or 0) + 1
    destination = settings.upload_dir / document.kb_id / f"{document.id}.v{version_num}{Path(current.file_path).suffix}"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(current.file_path, destination)
    version = DocumentVersion(document_id=document.id, version=version_num, file_path=str(destination.resolve()), status="queued")
    db.add(version)
    db.flush()
    job = IngestionJob(document_version_id=version.id, requested_by=user.id, state="queued")
    db.add(job)
    audit(db, user.id, "document.reindex", "document", document.id)
    db.commit()
    wake_worker()
    return {"document_id": document.id, "job_id": job.id, "status": "queued"}


@router.get("/jobs/{job_id}")
def get_job(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.get(IngestionJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "job_not_found", "message": "Job not found."})
    version = db.get(DocumentVersion, job.document_version_id)
    document = db.get(Document, version.document_id) if version else None
    if document is None:
        raise HTTPException(status_code=404, detail={"code": "job_not_found", "message": "Job not found."})
    require_document(db, document.id, user)
    return {"id": job.id, "kb_id": document.kb_id, "document_id": document.id, "filename": document.original_filename, "state": job.state, "progress": job.progress, "error": job.error}


@router.get("/knowledge-bases/{kb_id}/jobs")
def list_jobs(kb_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_kb(db, kb_id, user)
    rows = db.execute(
        select(IngestionJob, Document)
        .join(DocumentVersion, IngestionJob.document_version_id == DocumentVersion.id)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(Document.kb_id == kb_id, visible_document_filter(user.id, user.role == "admin"))
        .order_by(IngestionJob.created_at.desc())
        .limit(30)
    ).all()
    return [{"id": job.id, "kb_id": document.kb_id, "document_id": document.id, "filename": document.original_filename, "state": job.state, "progress": job.progress, "error": job.error} for job, document in rows]


@router.post("/search")
def search(payload: SearchRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    try:
        items = search_evidence(db, user, payload.kb_id, payload.query, mode=payload.mode, top_k=payload.top_k)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail={"code": "retrieval_unavailable", "message": str(exc)}) from exc
    result = []
    for item in items:
        result.append({**item.public(), "viewer_url": f"/api/v1/documents/{item.document_id}/source?chunk_id={item.chunk_id}"})
    return {"results": result, "mode": payload.mode}


@router.post("/chat/sessions", status_code=201)
def create_chat_session(payload: ChatSessionCreate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    require_kb(db, payload.kb_id, user)
    session = ChatSession(user_id=user.id, kb_id=payload.kb_id, title=payload.title.strip() or "New conversation")
    db.add(session)
    db.commit()
    db.refresh(session)
    return {"id": session.id, "kb_id": session.kb_id, "title": session.title, "created_at": session.created_at.isoformat()}


@router.get("/chat/sessions")
def list_chat_sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sessions = db.scalars(select(ChatSession).where(ChatSession.user_id == user.id).order_by(ChatSession.updated_at.desc()).limit(100)).all()
    visible = []
    for item in sessions:
        if require_kb_soft(db, item.kb_id, user):
            visible.append({"id": item.id, "kb_id": item.kb_id, "title": item.title, "updated_at": item.updated_at.isoformat()})
    return visible


def require_kb_soft(db: Session, kb_id: str, user: User) -> bool:
    from app.core.access import membership_role

    return membership_role(db, kb_id, user) is not None


def _chat_session(db: Session, session_id: str, user: User) -> ChatSession:
    session = db.get(ChatSession, session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "chat_not_found", "message": "Conversation not found."})
    require_kb(db, session.kb_id, user)
    return session


@router.get("/chat/sessions/{session_id}/messages")
def get_chat_messages(session_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    session = _chat_session(db, session_id, user)
    messages = db.scalars(select(Message).where(Message.session_id == session_id).order_by(Message.created_at)).all()
    ids = [message.id for message in messages]
    citations: dict[str, list[dict]] = {}
    if ids:
        rows = db.execute(
            select(MessageCitation, Chunk, Document, DocumentVersion)
            .join(Chunk, MessageCitation.chunk_id == Chunk.id)
            .join(DocumentVersion, Chunk.document_version_id == DocumentVersion.id)
            .join(Document, DocumentVersion.document_id == Document.id)
            .where(
                MessageCitation.message_id.in_(ids),
                Document.kb_id == session.kb_id,
                Document.current_version == DocumentVersion.version,
                Document.status == "indexed",
                visible_document_filter(user.id, user.role == "admin"),
            )
        ).all()
        for citation, chunk, document, _version in rows:
            citations.setdefault(citation.message_id, []).append(
                {"source_id": citation.source_id, "document_id": document.id, "filename": document.original_filename, "page": chunk.page_number, "section": chunk.section, "row": chunk.source_row, "chunk_id": chunk.id, "snippet": citation.quote, "viewer_url": f"/api/v1/documents/{document.id}/source?chunk_id={chunk.id}"}
            )
    return [{"id": message.id, "role": message.role, "content": message.content, "model": message.model_id, "latency_ms": message.latency_ms, "citations": citations.get(message.id, []), "created_at": message.created_at.isoformat()} for message in messages]


@router.delete("/chat/sessions/{session_id}", status_code=204)
def delete_chat_session(session_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    db.delete(_chat_session(db, session_id, user))
    db.commit()


@router.post("/chat/sessions/{session_id}/messages", status_code=201)
async def send_chat_message(session_id: str, payload: ChatMessageCreate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    session = _chat_session(db, session_id, user)
    if session.title == "New conversation":
        session.title = payload.query.strip()[:72]
    session.updated_at = datetime.now(timezone.utc)
    user_message = Message(session_id=session_id, role="user", content=payload.query)
    db.add(user_message)
    db.commit()
    result = await answer_query(db, user, session.kb_id, payload.query, mode=payload.mode)
    # A model call can take minutes. Revalidate the session, membership and
    # source versions under the write lock before saving or returning evidence.
    db.rollback()
    db.execute(text("BEGIN IMMEDIATE"))
    user = get_current_user(request, db)
    session = _chat_session(db, session_id, user)
    cited = {item["chunk_id"] for item in result["citations"]}
    if cited:
        current_ids = set(db.scalars(
            select(Chunk.id).join(DocumentVersion, Chunk.document_version_id == DocumentVersion.id)
            .join(Document, DocumentVersion.document_id == Document.id)
            .where(Chunk.id.in_(cited), Document.kb_id == session.kb_id,
                   Document.current_version == DocumentVersion.version, Document.status == "indexed",
                   visible_document_filter(user.id, user.role == "admin"))
        ))
        if current_ids != cited:
            raise HTTPException(409, detail={"code": "source_changed",
                                             "message": "A source changed during generation. Ask again."})
    assistant_message = Message(session_id=session_id, role="assistant", content=result["answer"], model_id=result["model"], latency_ms=result["latency_ms"])
    db.add(assistant_message)
    db.flush()
    for citation in result["citations"]:
        db.add(MessageCitation(message_id=assistant_message.id, chunk_id=citation["chunk_id"], source_id=citation["source_id"], quote=citation["snippet"], page_number=citation["page"], section=citation["section"]))
    session.updated_at = datetime.now(timezone.utc)
    if session.title == "New conversation":
        session.title = payload.query[:80]
    db.commit()
    return {"id": assistant_message.id, **result}


def _redact_log(text_value: str) -> str:
    rules = [
        (re.compile(r"(?i)\b(authorization\s*[:=]\s*bearer|bearer)\s+[A-Za-z0-9._~+/-]+=*"), r"\1 [REDACTED]"),
        (re.compile(r"(?i)\b(password|passwd|secret|token|api[_-]?key|client[_-]?secret)\s*[:=]\s*([^\s,;]+)"), r"\1=[REDACTED]"),
        (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
        (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"), "[REDACTED_JWT]"),
    ]
    for pattern, replacement in rules:
        text_value = pattern.sub(replacement, text_value)
    return text_value[:10000]


@router.post("/incidents/analyze")
async def analyze_incident(payload: IncidentRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    description = _redact_log(payload.description.strip())
    logs = _redact_log(payload.redacted_logs)
    result = await answer_query(db, user, payload.kb_id, description, mode="agentic", incident=True, incident_context=logs)
    passages = result['answer'] if not result['abstained'] else 'No supporting passages were found.'
    sections = {
        'incident_summary': _redact_log(description),
        'observed_evidence': logs or 'No diagnostic logs were supplied.',
        'documented_evidence': passages,
        'possible_root_causes': 'Only causes explicitly described in the cited passages are documented; applicability to this live incident is unverified.',
        'diagnostic_checks': 'Compare the observed symptoms with the checks in the cited evidence. No checks have been executed.',
        'resolution_steps': 'Follow only applicable, approved steps from the cited evidence after confirming the diagnosis.',
        'related_historical_incidents': 'See incident identifiers in the cited evidence; no additional history has been inferred.',
        'limitations': 'The system has no access to live infrastructure. Missing or mismatched evidence requires further investigation.',
    }
    result['sections'] = sections
    result['answer'] = '\n\n'.join(f"{key.replace('_', ' ').capitalize()}: {value}" for key, value in sections.items())
    return {**result, "logs_redacted_before_local_inference": True, "execution_policy": "Suggestions only. NexusRAG never runs production commands."}


@router.get("/health/live")
def health_live():
    return {"status": "alive"}


@router.get("/health/ready")
async def health_ready(request: Request, db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        database = True
        schema_current, schema_revision, schema_expected = schema_status(db)
    except Exception:
        database = False
        schema_current, schema_revision, schema_expected = False, None, None
    model = await model_status(requested_only=False)
    worker = getattr(request.app.state, "worker", None)
    worker_ready = worker is not None and not worker.done()
    from app.retrieval.embeddings import _model
    return {"status": "ready" if database and schema_current and worker_ready else "degraded",
            "database": database, "database_schema": "current" if schema_current else ("outdated" if database else "unavailable"),
            "database_revision": schema_revision, "database_expected_revision": schema_expected,
            "worker": worker_ready, "embedding_model": settings.embedding_model,
            "embedding_loaded": _model.cache_info().currsize > 0, "local_model": model}


async def model_status(requested_only: bool = True) -> dict:
    try:
        async with httpx.AsyncClient(timeout=2.5, trust_env=False) as client:
            response = await client.get(f"{settings.ollama_base_url}/api/tags")
            response.raise_for_status()
            names = [item.get("name", "") for item in response.json().get("models", [])]
            available = settings.llm_model in names
            return {"connected": True, "model": settings.llm_model, "model_available": available, "profile": settings.rag_profile}
    except Exception:
        return {"connected": False, "model": settings.llm_model, "model_available": False, "profile": settings.rag_profile, "message": "Ollama is not reachable on localhost."}


def detect_hardware() -> dict:
    ram_bytes = None
    try:
        if os.name == "nt":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                ram_bytes = int(status.ullTotalPhys)
        else:
            ram_bytes = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, OSError, ValueError):
        pass

    gpus = []
    gpu_detection = "unavailable"
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=2, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode == 0:
            gpu_detection = "none_found"
            for line in result.stdout.splitlines():
                name, separator, memory = line.partition(",")
                if name.strip():
                    gpus.append({"name": name.strip()[:120], "memory_total_mb": int(memory.strip()) if separator and memory.strip().isdigit() else None})
            if gpus:
                gpu_detection = "detected"
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return {
        "platform": sys.platform,
        "logical_cpu_threads": os.cpu_count(),
        "ram_total_gb": round(ram_bytes / (1024 ** 3), 1) if ram_bytes else None,
        "gpus": gpus,
        "gpu_detection": gpu_detection,
        "note": "Hardware values are detected from this machine. Ollama controls GPU offload; BGE embeddings and reranking use CPU.",
    }


def process_rss_mb() -> float | None:
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class ProcessMemoryCounters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

            counters = ProcessMemoryCounters()
            counters.cb = ctypes.sizeof(counters)
            kernel = ctypes.windll.kernel32
            kernel.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.windll.psapi
            get_process_memory_info = psapi.GetProcessMemoryInfo
            get_process_memory_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD]
            get_process_memory_info.restype = wintypes.BOOL
            if get_process_memory_info(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
                return round(counters.WorkingSetSize / (1024 ** 2), 1)
            return None
        resident_pages = int(Path("/proc/self/statm").read_text(encoding="ascii").split()[1])
        return round(resident_pages * os.sysconf("SC_PAGE_SIZE") / (1024 ** 2), 1)
    except (AttributeError, IndexError, OSError, ValueError):
        return None


@router.get("/models/status")
async def get_model_status(_user: User = Depends(get_current_user)):
    return {**(await model_status()), "hardware": detect_hardware()}


@router.get("/system/metrics")
def system_metrics(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "admin_required", "message": "Only the install owner can view system metrics."})
    documents = db.scalar(select(func.count(Document.id))) or 0
    chunks = db.scalar(select(func.count(Chunk.id))) or 0
    queued = db.scalar(select(func.count(IngestionJob.id)).where(IngestionJob.state.in_(["queued", "running"]))) or 0
    rss_mb = process_rss_mb()
    return {"documents": documents, "chunks": chunks, "active_jobs": queued, "process_rss_mb": rss_mb, "memory_note": "Backend RSS only; Ollama, browser, frontend, and OS memory are separate."}


@router.get("/settings/models")
async def model_settings(user: User = Depends(get_current_user)):
    return {
        "profile": settings.rag_profile,
        "llm_model": settings.llm_model,
        "embedding_model": settings.embedding_model,
        "reranker_model": settings.reranker_model if settings.enable_reranker else None,
        "reranker_enabled": settings.enable_reranker,
        "reranker_runtime": "FastEmbed ONNX CPU; legacy MiniLM names map to Xenova/ms-marco-MiniLM-L-6-v2",
        "context_chars": settings.rag_context_chars,
        "model_status": await model_status(),
        "hardware": detect_hardware(),
    }


@router.get("/admin/users")
def admin_users(_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if _user.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "admin_required", "message": "Only the install owner can manage accounts."})
    rows = db.scalars(select(User).order_by(User.created_at.desc())).all()
    return [{"id": row.id, "email": row.email, "display_name": row.display_name, "role": row.role, "active": row.is_active, "created_at": row.created_at.isoformat()} for row in rows]


@router.post("/admin/users", status_code=201)
def create_user(payload: AdminUserCreate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    if user.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "admin_required", "message": "Only the install owner can create accounts."})
    email = payload.email
    password = payload.password
    display_name = payload.display_name.strip()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail={"code": "email_exists", "message": "An account already uses this email."})
    account = User(email=email, password_hash=hash_password(password), display_name=display_name, role="user")
    db.add(account)
    audit(db, user.id, "admin.user.create", "user")
    db.commit()
    db.refresh(account)
    return user_public(account)


@router.get("/admin/audit")
def admin_audit(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "admin_required", "message": "Only the install owner can view the audit log."})
    rows = db.scalars(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(200)).all()
    return [{"id": row.id, "actor_id": row.actor_id, "action": row.action, "target_type": row.target_type, "target_id": row.target_id, "success": row.success, "created_at": row.created_at.isoformat()} for row in rows]


def _gold_queries() -> list[dict]:
    path = Path(__file__).resolve().parents[3] / "demo_data" / "gold_queries.json"
    try:
        queries = json.loads(path.read_text(encoding="utf-8"))
        labels = json.loads(path.with_name('gold_answers.json').read_text(encoding='utf-8'))
        if len(queries) != len(labels):
            return []
        return [{**query, **label} for query, label in zip(queries, labels)]
    except (OSError, json.JSONDecodeError):
        return []


def _metric_summary(db: Session, user: User, kb_id: str, method: str, dataset: list[dict]) -> dict:
    from app.rag.graph import run_adaptive_search
    from app.rag.service import _evidence_supported

    reciprocal_ranks = []
    recalls = []
    recalls5 = []
    latencies = []
    abstentions = []
    total = 0
    for sample in dataset:
        started = time.perf_counter()
        if method == "dense":
            results = search_evidence(db, user, kb_id, sample["query"], mode="dense", top_k=10)
        elif method == "adaptive":
            results = run_adaptive_search(db, user, kb_id, sample["query"], mode="advanced")
        elif method == "hybrid_rerank":
            results = search_evidence(db, user, kb_id, sample["query"], mode="advanced", top_k=10)
        else:
            results = search_evidence(db, user, kb_id, sample["query"], mode="hybrid", top_k=10)
        latencies.append((time.perf_counter() - started) * 1000)
        total += 1
        expected = sample.get("expected_filename")
        positions = [index + 1 for index, item in enumerate(results[:10]) if item.filename == expected] if expected else []
        recalls.append(1 if positions else 0)
        recall_at_5 = 1 if any(position <= 5 for position in positions) else 0
        recalls5.append(recall_at_5)
        reciprocal_ranks.append(1 / positions[0] if positions else 0)
        abstentions.append((not _evidence_supported(results)) if sample.get("should_abstain", False) else False)
    ordered = sorted(latencies)
    p95 = ordered[min(len(ordered) - 1, int((len(ordered) - 1) * 0.95))] if ordered else None
    return {
        "method": method,
        "queries": total,
        "recall_at_5": round(sum(recalls5) / total, 4) if total else None,
        "recall_at_10": round(sum(recalls) / total, 4) if total else None,
        "mrr_at_10": round(sum(reciprocal_ranks) / total, 4) if total else None,
        "abstention_on_labeled_missing": round(sum(abstentions) / max(1, sum(1 for x in dataset if x.get("should_abstain"))), 4) if any(x.get("should_abstain") for x in dataset) else None,
        "latency_p50_ms": round(median(latencies), 2) if latencies else None,
        "latency_p95_ms": round(p95, 2) if p95 is not None else None,
    }


@router.post("/evaluations/run", status_code=201)
def run_evaluation(payload: EvaluationRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    if user.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "admin_required", "message": "Only the install owner can run benchmarks."})
    kb_id = payload.kb_id
    require_kb(db, kb_id, user)
    dataset = _gold_queries()
    if not dataset:
        raise HTTPException(status_code=503, detail={"code": "evaluation_dataset_missing", "message": "The labeled demo query set is missing."})
    try:
        from app.evaluation import metric_summary
        methods = [metric_summary(db, user, kb_id, method, dataset) for method in ("dense", "hybrid", "hybrid_rerank", "adaptive")]
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail={"code": "evaluation_unavailable", "message": str(exc)}) from exc
    results = {"methods": methods, "dataset_size": len(dataset), "reranker_enabled": settings.enable_reranker, "memory_mb": process_rss_mb(), "note": "Passage labels, 28 answerable and 3 missing queries. Recall/MRR exclude missing queries; Precision@5 uses five slots. Missing labeled sources score zero. Latency includes embeddings; RSS is sampled after the run, not peak. Generation quality: NOT MEASURED here; see the benchmark JSON for measured reference-term coverage and exact quote support."}
    run = EvaluationRun(user_id=user.id, kb_id=kb_id, dataset_version="synthetic-v1", config_json=json.dumps({"embedding_model": settings.embedding_model, "llm_model": settings.llm_model}), results_json=json.dumps(results))
    db.add(run)
    audit(db, user.id, "evaluation.run", "evaluation", run.id)
    db.commit()
    return {"id": run.id, **results, "created_at": run.created_at.isoformat()}


@router.get("/evaluations/runs")
def list_evaluation_runs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "admin_required", "message": "Only the install owner can view evaluation runs."})
    runs = db.scalars(select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(50)).all()
    return [{"id": run.id, "kb_id": run.kb_id, "dataset_version": run.dataset_version, "results": json.loads(run.results_json), "created_at": run.created_at.isoformat()} for run in runs]


@router.get("/evaluations/runs/{run_id}")
def get_evaluation_run(run_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "admin_required", "message": "Only the install owner can view evaluation runs."})
    run = db.get(EvaluationRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail={"code": "evaluation_not_found", "message": "Evaluation not found."})
    return {"id": run.id, "kb_id": run.kb_id, "results": json.loads(run.results_json), "created_at": run.created_at.isoformat()}


@router.get("/knowledge-bases/{kb_id}/stats")
def knowledge_base_stats(kb_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_kb(db, kb_id, user)
    docs = db.scalar(select(func.count(Document.id)).where(Document.kb_id == kb_id, visible_document_filter(user.id, user.role == "admin"))) or 0
    chunks = db.scalar(
        select(func.count(Chunk.id))
        .join(DocumentVersion, Chunk.document_version_id == DocumentVersion.id)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(Document.kb_id == kb_id, Document.status == "indexed", Document.current_version == DocumentVersion.version, visible_document_filter(user.id, user.role == "admin"))
    ) or 0
    jobs = db.scalar(select(func.count(IngestionJob.id)).join(DocumentVersion).join(Document).where(Document.kb_id == kb_id, IngestionJob.state.in_(["queued", "running"]), visible_document_filter(user.id, user.role == "admin"))) or 0
    return {"documents": docs, "chunks": chunks, "active_jobs": jobs}
