"""
Code-aware lexical tokenizer for TLDRGraph hybrid file search.

Splits CamelCase, PascalCase, snake_case, kebab-case, file paths, and HTTP
routes while preserving exact identifiers so both natural-language queries and
exact symbol/error-code lookups hit with high precision.
"""

from __future__ import annotations

import re
from typing import Iterable, List, Set

_WORD_RE = re.compile(r"[A-Za-z0-9_]+")
_SUBWORD_RE = re.compile(r"[A-Z]+(?![a-z])|[A-Z][a-z]+|[a-z]+|[0-9]+")

STOPWORDS: Set[str] = {
    "the", "and", "for", "with", "that", "this", "from", "into", "when",
    "where", "what", "which", "have", "has", "had", "not", "are", "was",
    "were", "will", "would", "should", "could", "can", "may", "might",
    "also", "than", "then", "there", "their", "they", "them", "these",
    "those", "does", "did", "done", "doing", "been", "being", "its",
    "our", "your", "you", "all", "any", "some", "such", "only", "own",
    "same", "so", "too", "very", "just", "now", "how", "why", "who",
}


def split_identifier(token: str) -> List[str]:
    """Expand a code identifier into lowercase subwords plus full token."""
    out: List[str] = []
    lower = token.lower()
    if len(lower) > 1 and lower not in STOPWORDS:
        out.append(lower)
    for part in _SUBWORD_RE.findall(token):
        sub = part.lower()
        if len(sub) > 1 and sub != lower and sub not in STOPWORDS:
            out.append(sub)
    return out


def tokenize_code(text: str) -> List[str]:
    """Tokenize source code, paths, symbols, or natural-language queries."""
    if not text:
        return []
    result: List[str] = []
    for raw in _WORD_RE.findall(text):
        result.extend(split_identifier(raw))
    return result


def humanize_identifier(text: str) -> str:
    """Convert `AuthMiddleware` or `user_session.ts` into `Auth Middleware`."""
    if not text:
        return ""
    parts: List[str] = []
    for raw in _WORD_RE.findall(text):
        subs = _SUBWORD_RE.findall(raw)
        parts.extend(subs if subs else [raw])
    return " ".join(parts)


def build_fts_index_text(text: str) -> str:
    """Produce space-separated expanded tokens suitable for SQLite FTS5."""
    return " ".join(tokenize_code(text))


def build_fts_or_query(query: str, max_terms: int = 32) -> str:
    """Build a safe SQLite FTS5 `OR` query string from arbitrary user text."""
    seen: Set[str] = set()
    terms: List[str] = []
    for tok in tokenize_code(query):
        if tok in seen or tok in STOPWORDS:
            continue
        seen.add(tok)
        terms.append(f'"{tok}"')
        if len(terms) >= max_terms:
            break
    return " OR ".join(terms)


def unique_tokens(items: Iterable[str]) -> List[str]:
    """Tokenize an iterable of strings and deduplicate while preserving order."""
    seen: Set[str] = set()
    out: List[str] = []
    for item in items:
        for tok in tokenize_code(item):
            if tok not in seen:
                seen.add(tok)
                out.append(tok)
    return out
