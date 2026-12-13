from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Document, KnowledgeBase, KnowledgeBaseMembership, User


def membership_role(db: Session, kb_id: str, user: User) -> str | None:
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        return None
    if user.role == "admin":
        return "owner"
    if kb.owner_id == user.id:
        return "owner"
    return db.scalar(
        select(KnowledgeBaseMembership.role).where(
            KnowledgeBaseMembership.kb_id == kb_id,
            KnowledgeBaseMembership.user_id == user.id,
        )
    )


def require_kb(db: Session, kb_id: str, user: User, write: bool = False) -> str:
    role = membership_role(db, kb_id, user)
    if role is None:
        raise HTTPException(status_code=404, detail={"code": "knowledge_base_not_found", "message": "Knowledge base not found."})
    if write and role not in {"owner", "editor"}:
        raise HTTPException(status_code=403, detail={"code": "editor_required", "message": "You need editor access to change this knowledge base."})
    return role


def visible_document_filter(user_id: str, is_admin: bool = False):
    if is_admin:
        return True
    return (Document.visibility == "kb") | (Document.uploaded_by == user_id)


def require_document(db: Session, document_id: str, user: User, write: bool = False) -> tuple[Document, str]:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail={"code": "document_not_found", "message": "Document not found."})
    role = require_kb(db, document.kb_id, user, write=write)
    if document.visibility == "private" and document.uploaded_by != user.id and user.role != "admin":
        raise HTTPException(status_code=404, detail={"code": "document_not_found", "message": "Document not found."})
    return document, role
