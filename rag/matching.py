"""Matches a gold quote (copied from the .rst source) to a chunk.

Chunk boundaries and my table flattening never line up exactly with the
quoted spans, so both sides are reduced to word tokens (markup stripped) and
the quote must appear in the chunk in order, allowing at most `max_gap`
extra tokens between consecutive quote tokens. The gap absorbs things like
the "pathlib:" column label I add to table rows.
"""

import re

from rag.chunker import clean_inline

WORD_RE = re.compile(r"[a-z0-9_%]+(?:\.[a-z0-9_]+)*")


def words(text: str) -> list[str]:
    return WORD_RE.findall(clean_inline(text).lower())


def quote_in_chunk(quote: str, chunk_text: str, max_gap: int = 3) -> bool:
    q, c = words(quote), words(chunk_text)
    if not q:
        return False
    for start in (i for i, w in enumerate(c) if w == q[0]):
        pos, ok = start, True
        for token in q[1:]:
            window = c[pos + 1: pos + 2 + max_gap]
            if token not in window:
                ok = False
                break
            pos = pos + 1 + window.index(token)
        if ok:
            return True
    return False
