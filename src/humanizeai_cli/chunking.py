"""Paragraph- and sentence-aware chunking for long documents."""

from __future__ import annotations

import re
from dataclasses import dataclass

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


@dataclass
class TextChunk:
    """A single chunk of text paired with the separator that originally followed it."""

    text: str
    separator: str = ""


def _split_long_paragraph(paragraph: str, max_words: int) -> list[str]:
    """Break one over-long paragraph on sentence boundaries, then on words."""
    sentences = [s for s in _SENTENCE_SPLIT.split(paragraph.strip()) if s.strip()]
    pieces: list[str] = []
    buffer: list[str] = []
    count = 0

    for sentence in sentences:
        size = len(sentence.split())
        if size > max_words:  # overlong single sentence: hard split at word boundary
            if buffer:
                pieces.append(" ".join(buffer))
                buffer, count = [], 0
            words = sentence.split()
            for i in range(0, len(words), max_words):
                pieces.append(" ".join(words[i : i + max_words]))
            continue
        if buffer and count + size > max_words:
            pieces.append(" ".join(buffer))
            buffer, count = [], 0
        buffer.append(sentence)
        count += size

    if buffer:
        pieces.append(" ".join(buffer))
    return pieces


def _flush_chunk(buffer: list[tuple[str, str]]) -> TextChunk:
    text = "".join(piece + sep for piece, sep in buffer[:-1]) + buffer[-1][0]
    return TextChunk(text=text, separator=buffer[-1][1])


def chunk_text(text: str, max_words: int) -> list[TextChunk]:
    """Split text into ``<= max_words`` chunks, preferring paragraph then sentence breaks."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []
    if max_words <= 0:
        return [TextChunk(normalized)]

    parts = re.split(r"(\n[ \t]*\n+)", normalized)
    units: list[tuple[str, str]] = []
    i = 0
    while i < len(parts):
        paragraph = parts[i].strip()
        separator = parts[i + 1] if i + 1 < len(parts) else ""
        i += 2
        if not paragraph:
            continue
        if len(paragraph.split()) <= max_words:
            units.append((paragraph, separator))
        else:
            pieces = _split_long_paragraph(paragraph, max_words)
            for j, piece in enumerate(pieces):
                units.append((piece, separator if j == len(pieces) - 1 else " "))

    chunks: list[TextChunk] = []
    buffer: list[tuple[str, str]] = []
    count = 0
    for piece, separator in units:
        size = len(piece.split())
        if buffer and count + size > max_words:
            chunks.append(_flush_chunk(buffer))
            buffer, count = [], 0
        buffer.append((piece, separator))
        count += size
    if buffer:
        chunks.append(_flush_chunk(buffer))
    return chunks
