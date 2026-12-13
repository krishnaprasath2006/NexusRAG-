"""Transactional invalidation of source-derived data before replacing/deleting chunks."""
from sqlalchemy import delete, select, text, update
from app.db.models import Message, MessageCitation


def invalidate_chunks(db, chunk_ids):
    # Keep statements below SQLite parameter limits even for large documents.
    for offset in range(0, len(chunk_ids), 400):
        batch = chunk_ids[offset:offset + 400]
        message_ids = list(db.scalars(select(MessageCitation.message_id).where(MessageCitation.chunk_id.in_(batch))))
        for mid in set(message_ids):
            db.execute(update(Message).where(Message.id == mid).values(
                content="This answer was withdrawn because a cited source was deleted or replaced."))
            db.execute(delete(MessageCitation).where(MessageCitation.message_id == mid))
        params = {f"c{i}": value for i, value in enumerate(batch)}
        placeholders = ','.join(':' + key for key in params)
        db.execute(text(f"DELETE FROM fts_chunks WHERE chunk_id IN ({placeholders})"), params)
