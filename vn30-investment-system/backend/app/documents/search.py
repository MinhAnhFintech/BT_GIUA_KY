"""Full-text search (SQLite FTS5) and extractive summaries with page citations.

User text never reaches FTS5 syntax: every term is quoted. Snippets come back as segments
``{"text", "match"}`` so the UI renders plain text (no HTML from the server). A summary is a
list of verbatim sentences from the document, each with its page number; when nothing in
the document matches, the answer is "không tìm thấy" rather than generated text.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from sqlalchemy import text

from backend.app.documents import DocumentError

START, END = "\x02", "\x03"


def fold(value: str) -> str:
    """Lower case without diacritics (đ -> d), for matching only."""
    value = unicodedata.normalize("NFD", value.lower()).replace("đ", "d")
    return "".join(c for c in value if unicodedata.category(c) != "Mn")


def term_list(q: str) -> list[str]:
    """Terms of a query; a double-quoted part stays one phrase. Symbols become spaces."""
    q = unicodedata.normalize("NFC", q or "").strip()
    parts = re.findall(r'"([^"]+)"|(\S+)', q)
    terms = [re.sub(r"[^\w\s\-./%]", " ", phrase or word).strip() for phrase, word in parts]
    return [t for t in terms if t]


def fts_query(q: str) -> str:
    """AND of quoted terms (FTS5 operators typed by the user are data, not syntax)."""
    terms = term_list(q)
    if not terms:
        raise DocumentError("EMPTY_QUERY", "Nhập từ khóa tìm kiếm")
    if len(terms) > 12:
        raise DocumentError("QUERY_TOO_LONG", "Tối đa 12 từ khóa")
    return " ".join('"' + t.replace('"', '""') + '"' for t in terms)


def accented(term: str) -> bool:
    """True when the user typed tone marks or đ: then the match must keep them."""
    return fold(term) != term.lower()


def _pattern(needle: str) -> str:
    words = r"\s+".join(re.escape(w) for w in needle.split())
    return rf"(?<!\w){words}(?!\w)"


def contains(value: str, term: str) -> bool:
    """Whole-word match; accent-sensitive for accented terms ("cổ tức" is not "cơ tục")."""
    if accented(term):
        haystack, needle = unicodedata.normalize("NFC", value).lower(), term.lower()
    else:
        haystack, needle = fold(value), fold(term)
    return re.search(_pattern(needle), haystack) is not None


def exact_snippet(body: str, terms: list[str], width: int = 160) -> str:
    """Window around the first exact occurrence, every exact occurrence in it marked."""
    flat = " ".join(unicodedata.normalize("NFC", body).split())
    lower = flat.lower()
    spans = sorted(m.span() for term in terms for m in re.finditer(_pattern(term.lower()), lower))
    if not spans:
        return flat[:width]
    # Anchor on the whole query as a phrase when it occurs, else on the first term found.
    phrase = re.search(_pattern(" ".join(terms).lower()), lower)
    anchor = phrase.span() if phrase else spans[0]
    left = max(0, anchor[0] - width // 2)
    right = min(len(flat), anchor[1] + width // 2)
    out, cursor = [], left
    for a, b in spans:
        if a < cursor or b > right:
            continue
        out += [flat[cursor:a], START, flat[a:b], END]
        cursor = b
    out.append(flat[cursor:right])
    return ("…" if left else "") + "".join(out) + ("…" if right < len(flat) else "")


def segments(snippet: str) -> list[dict[str, Any]]:
    out, matched = [], False
    for piece in re.split(f"([{START}{END}])", snippet):
        if piece == START:
            matched = True
        elif piece == END:
            matched = False
        elif piece:
            out.append({"text": piece, "match": matched})
    return out


def _filters(symbol, doc_type, year) -> tuple[str, dict[str, Any]]:
    clauses, params = [], {}
    if symbol:
        clauses.append("d.symbol = :symbol")
        params["symbol"] = symbol.upper()
    if doc_type:
        clauses.append("d.doc_type = :doc_type")
        params["doc_type"] = doc_type
    if year:
        clauses.append("d.fiscal_year = :year")
        params["year"] = year
    return "".join(f" AND {c}" for c in clauses), params


def search(
    engine,
    q: str,
    symbol: str | None = None,
    doc_type: str | None = None,
    year: int | None = None,
    limit: int = 20,
    offset: int = 0,
    snippet_tokens: int = 24,
) -> tuple[list[dict[str, Any]], int]:
    """Matching pages, best first (bm25), with the document they belong to.

    FTS5 folds tone marks, so "co tuc" finds "cổ tức". When the user types tone marks the
    candidates are filtered to pages containing the terms exactly as typed, and snippets
    mark only those occurrences.
    """
    match = fts_query(q)
    terms = term_list(q)
    strict = any(accented(t) for t in terms)
    where, params = _filters(symbol, doc_type, year)
    params |= {"match": match, "limit": limit, "offset": offset}
    base = (
        "FROM document_pages_fts f JOIN document_pages p ON p.id = f.rowid "
        "JOIN documents d ON d.id = p.document_id WHERE document_pages_fts MATCH :match" + where
    )
    columns = (
        "SELECT d.id, d.symbol, d.doc_type, d.fiscal_year, d.title, p.page_no, p.text AS body, "
        f"snippet(document_pages_fts, 0, '{START}', '{END}', '…', {int(snippet_tokens)}) "
        "AS snip, bm25(document_pages_fts) AS rank "
    )
    with engine.connect() as connection:
        if strict:
            rows = connection.execute(text(columns + base + " ORDER BY rank"), params).all()
            rows = [r for r in rows if all(contains(r.body, t) for t in terms)]
            total, rows = len(rows), rows[offset : offset + limit]
        else:
            total = connection.execute(text("SELECT count(*) " + base), params).scalar_one()
            rows = connection.execute(
                text(columns + base + " ORDER BY rank LIMIT :limit OFFSET :offset"), params
            ).all()
    hits = [
        {
            "document_id": r.id,
            "symbol": r.symbol,
            "doc_type": r.doc_type,
            "fiscal_year": r.fiscal_year,
            "title": r.title,
            "page": r.page_no,
            "snippet": segments(exact_snippet(r.body, terms) if strict else r.snip),
            "rank": round(float(r.rank), 4),
        }
        for r in rows
    ]
    return hits, int(total)


PARAGRAPH = re.compile(r"\n\s*\n")
# A sentence ends at . ! ? followed by a space and a capital, a digit or an opening quote.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"“(\[0-9A-ZÀ-ỸĐ])")


def sentences(body: str, max_chars: int) -> list[str]:
    """Sentences of a page. Lines of a paragraph are joined first (a PDF line break is not a
    sentence end); a "sentence" longer than ``max_chars`` (tables, lists) falls back to its
    original lines."""
    out = []
    for paragraph in PARAGRAPH.split(body):
        lines = [" ".join(line.split()) for line in paragraph.splitlines() if line.strip()]
        for sentence in SENTENCE_END.split(" ".join(lines)):
            sentence = " ".join(sentence.split())
            if len(sentence) <= max_chars:
                out.append(sentence)
            else:
                out += [line for line in lines if line in sentence]
    return out


def summarize(
    engine, document_id: int, terms: list[str], cfg: dict[str, Any]
) -> list[dict[str, Any]]:
    """Up to ``max_sentences`` verbatim sentences matching ``terms``, in page order.

    Sentences are ranked by how many distinct terms they contain (ties: earlier page), then
    re-ordered by page so the result reads like the document. Accented terms match only with
    their tone marks.
    """
    spec = cfg["summary"]
    terms = [t.strip() for t in terms if t.strip()]
    if not terms:
        raise DocumentError("EMPTY_QUERY", "Cần chủ đề hoặc từ khóa")
    with engine.connect() as connection:
        pages = connection.execute(
            text(
                "SELECT page_no, text FROM document_pages WHERE document_id = :id "
                "AND method != 'none' ORDER BY page_no"
            ),
            {"id": document_id},
        ).all()
    candidates = []
    for page_no, body in pages:
        for sentence in sentences(body, spec["max_sentence_chars"]):
            if len(sentence) < spec["min_sentence_chars"]:
                continue
            hit = [t for t in terms if contains(sentence, t)]
            if hit:
                candidates.append((-len(hit), page_no, sentence, hit))
    seen, picked = set(), []
    for _, page_no, sentence, hit in sorted(candidates, key=lambda c: (c[0], c[1])):
        if fold(sentence) in seen:
            continue
        seen.add(fold(sentence))
        picked.append({"page": page_no, "text": sentence, "matched_terms": hit})
        if len(picked) == spec["max_sentences"]:
            break
    return sorted(picked, key=lambda s: s["page"])
