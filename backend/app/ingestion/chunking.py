import hashlib
import re
from dataclasses import dataclass

from app.ingestion.parsers import SourceUnit


@dataclass
class ChunkDraft:
    text: str
    page_number: int | None
    section: str | None
    source_row: int | None
    excerpt_start: int
    excerpt_end: int
    content_hash: str
    token_count: int


def make_chunks(units: list[SourceUnit], target_chars: int, overlap_chars: int) -> list[ChunkDraft]:
    target_chars = max(500, min(target_chars, 6000))
    overlap_chars = max(0, min(overlap_chars, target_chars // 3))
    result: list[ChunkDraft] = []
    for unit in units:
        text = re.sub(r"[ \t]+", " ", unit.text).strip()
        start = 0
        while start < len(text):
            end = min(start + target_chars, len(text))
            if end < len(text):
                boundary = text.rfind(" ", start + target_chars // 2, end)
                if boundary > start:
                    end = boundary
            fragment = text[start:end].strip()
            if fragment:
                result.append(
                    ChunkDraft(
                        text=fragment,
                        page_number=unit.page_number,
                        section=unit.section,
                        source_row=unit.source_row,
                        excerpt_start=start,
                        excerpt_end=end,
                        content_hash=hashlib.sha256(fragment.encode("utf-8")).hexdigest(),
                        token_count=max(1, len(fragment.split())),
                    )
                )
            if end >= len(text):
                break
            start = max(start + 1, end - overlap_chars)
    return result
