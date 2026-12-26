"""PostgreSQL-backed handbook knowledge: Markdown import and keyword retrieval.

Runtime retrieval reads only ``knowledge_documents`` / ``knowledge_chunks``.
The source Markdown file is used solely by the import step so document
versions, hashes and line-level evidence stay in PostgreSQL.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models.knowledge import KnowledgeChunk, KnowledgeDocument

MAX_CHUNK_CHARS = 1200
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_TERM_RE = re.compile(r"[A-Za-z0-9]+|[一-鿿]+")


@dataclass(frozen=True)
class HandbookChunk:
    section_path: str
    content: str
    start_line: int
    end_line: int
    chunk_index: int


def _clean_heading(raw: str) -> str:
    return raw.strip().strip("*").strip()


def _clean_line(line: str) -> str:
    cleaned = _IMAGE_RE.sub("[图片]", line)
    cleaned = _LINK_RE.sub(r"\1", cleaned)
    return cleaned.rstrip()


def tokenize_query(query: str) -> list[str]:
    """Extract recall terms: latin words, short CJK runs and CJK bigrams."""
    terms: list[str] = []
    seen: set[str] = set()

    def add(term: str) -> None:
        term = term.strip().lower()
        if len(term) >= 2 and term not in seen:
            seen.add(term)
            terms.append(term)

    for match in _TERM_RE.findall(query):
        if match.isascii():
            add(match)
        elif len(match) <= 6:
            add(match)
            for i in range(len(match) - 1):
                add(match[i : i + 2])
        else:
            for i in range(len(match) - 1):
                add(match[i : i + 2])
    return terms


def chunk_markdown(text: str) -> list[HandbookChunk]:
    """Split Markdown by heading + paragraph units, preserving source lines."""
    lines = text.splitlines()
    headings: list[tuple[int, str]] = []
    chunks: list[HandbookChunk] = []

    buffer: list[str] = []
    buffer_start: int | None = None
    buffer_end: int | None = None

    def section_path() -> str:
        return " > ".join(title for _, title in headings)

    def flush() -> None:
        nonlocal buffer, buffer_start, buffer_end
        content = "\n".join(buffer).strip()
        if content and buffer_start is not None and buffer_end is not None:
            chunks.append(
                HandbookChunk(
                    section_path=section_path(),
                    content=content,
                    start_line=buffer_start,
                    end_line=buffer_end,
                    chunk_index=len(chunks),
                )
            )
        buffer = []
        buffer_start = None
        buffer_end = None

    index = 0
    while index < len(lines):
        raw = lines[index]
        heading = _HEADING_RE.match(raw)
        if heading:
            flush()
            level = len(heading.group(1))
            title = _clean_heading(heading.group(2))
            headings = [(lvl, name) for lvl, name in headings if lvl < level]
            headings.append((level, title))
            index += 1
            continue

        if not raw.strip():
            index += 1
            continue

        # One paragraph/table-row run is one unit; flush before it overflows.
        unit_start = index
        unit_lines: list[str] = []
        while index < len(lines):
            current = lines[index]
            if not current.strip() or _HEADING_RE.match(current):
                break
            unit_lines.append(_clean_line(current))
            index += 1
        unit = "\n".join(unit_lines)
        if buffer and len("\n".join(buffer)) + len(unit) + 1 > MAX_CHUNK_CHARS:
            flush()
        if buffer_start is None:
            buffer_start = unit_start + 1
        buffer.extend(unit_lines)
        buffer_end = unit_start + len(unit_lines)

    flush()
    return chunks


def evidence_ref(document_name: str, start_line: int, end_line: int) -> str:
    if start_line == end_line:
        return f"knowledge:{document_name}:L{start_line}"
    return f"knowledge:{document_name}:L{start_line}-{end_line}"


def _score(chunk: KnowledgeChunk, query: str, terms: list[str]) -> float:
    score = 0.0
    haystack = chunk.search_text.lower()
    section = chunk.section_path.lower()
    content = chunk.content.lower()
    phrase = query.strip().lower()
    if len(phrase) >= 2 and phrase in haystack:
        score += 10.0
    for term in terms:
        in_section = section.count(term)
        in_content = content.count(term)
        if in_section:
            score += 3.0 + in_section
        if in_content:
            score += min(in_content, 5) * 1.0
    return score


async def import_handbook(
    session: AsyncSession,
    *,
    tenant_id: int,
    path: Path,
) -> dict[str, Any]:
    """Import (or reuse) one handbook version in PostgreSQL for a tenant."""
    raw = await asyncio.to_thread(path.read_bytes)
    text = raw.decode("utf-8", errors="replace")
    content_hash = hashlib.sha256(raw).hexdigest()
    name = path.name

    existing = (
        await session.execute(
            select(KnowledgeDocument).where(
                KnowledgeDocument.tenant_id == tenant_id,
                KnowledgeDocument.name == name,
                KnowledgeDocument.content_hash == content_hash,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return {
            "document_id": existing.id,
            "name": existing.name,
            "version": existing.version,
            "status": existing.status,
            "chunk_count": existing.chunk_count,
            "content_hash": content_hash,
            "reused": True,
        }

    chunks = chunk_markdown(text)
    title = next(
        (
            line.lstrip("# ").strip("*").strip()
            for line in text.splitlines()
            if line.startswith("# ")
        ),
        name,
    )
    latest_version = (
        await session.execute(
            select(func.coalesce(func.max(KnowledgeDocument.version), 0)).where(
                KnowledgeDocument.tenant_id == tenant_id,
                KnowledgeDocument.name == name,
            )
        )
    ).scalar_one()

    active = (
        (
            await session.execute(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.tenant_id == tenant_id,
                    KnowledgeDocument.name == name,
                    KnowledgeDocument.status == "active",
                )
            )
        )
        .scalars()
        .all()
    )
    for document in active:
        document.status = "superseded"

    document = KnowledgeDocument(
        tenant_id=tenant_id,
        name=name,
        title=title,
        source_path=str(path),
        content_hash=content_hash,
        version=int(latest_version or 0) + 1,
        status="active",
        chunk_count=len(chunks),
        doc_metadata={"source_format": "markdown", "runtime_store": "postgresql"},
    )
    session.add(document)
    await session.flush()

    for chunk in chunks:
        session.add(
            KnowledgeChunk(
                tenant_id=tenant_id,
                document_id=document.id,
                section_path=chunk.section_path,
                content=chunk.content,
                search_text=f"{chunk.section_path}\n{chunk.content}",
                start_line=chunk.start_line,
                end_line=chunk.end_line,
                chunk_index=chunk.chunk_index,
                embedding=None,
                doc_metadata={
                    "document_name": name,
                    "evidence_ref": evidence_ref(name, chunk.start_line, chunk.end_line),
                },
            )
        )
    await session.flush()
    return {
        "document_id": document.id,
        "name": name,
        "version": document.version,
        "status": document.status,
        "chunk_count": len(chunks),
        "content_hash": content_hash,
        "reused": False,
    }


async def search_knowledge_chunks(
    session: AsyncSession,
    *,
    tenant_id: int,
    query: str,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Retrieve active handbook chunks for one tenant from PostgreSQL."""
    terms = tokenize_query(query)
    if not terms:
        return []

    conditions = [KnowledgeChunk.search_text.ilike(f"%{term}%") for term in terms]
    rows = (
        await session.execute(
            select(KnowledgeChunk, KnowledgeDocument.name, KnowledgeDocument.version)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .where(
                KnowledgeChunk.tenant_id == tenant_id,
                KnowledgeDocument.tenant_id == tenant_id,
                KnowledgeDocument.status == "active",
            )
            .where(or_(*conditions))
            .order_by(KnowledgeChunk.start_line)
            .limit(200)
        )
    ).all()

    scored = [
        (_score(chunk, query, terms), chunk, doc_name, version)
        for chunk, doc_name, version in rows
    ]
    scored.sort(key=lambda item: (-item[0], item[1].start_line, item[1].chunk_index))

    results: list[dict[str, Any]] = []
    for score, chunk, doc_name, version in scored[: max(1, min(limit, 10))]:
        if score <= 0:
            continue
        results.append(
            {
                "score": round(score, 3),
                "document": doc_name,
                "version": version,
                "section_path": chunk.section_path,
                "content": chunk.content,
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
                "evidence_ref": evidence_ref(doc_name, chunk.start_line, chunk.end_line),
                "source_type": "knowledge",
            }
        )
    return results
