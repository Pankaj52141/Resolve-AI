"""Organisational memory: retrieval over documentation, business rules, resolved
bugs, historical PRDs, past cases and lessons learned from human feedback.

Retrieval is lexical BM25 computed in-process. At this corpus size (hundreds
of items) it is fast, free, deterministic and explainable; the interface is
deliberately narrow so it can be swapped for pgvector/hybrid search later.
Conflict handling: results carry status/authority/effective_date so the agent
(and the prompt rules) can prefer current, authoritative sources and surface
contradictions instead of silently picking one.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from sqlalchemy.orm import Session

from .models import Case, KnowledgeItem

_STOP = set("""a an the and or but if of to in on at for from by with is are was were be been being this that
these those it its we you they i our your their not no do does did have has had can could should would will
shall may might must about into than then there here what which who whom why how when where all any each
please need want get got also just very so as up out""".split())


def tokenize(text: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+", (text or "").lower())
    out = []
    for t in toks:
        if t in _STOP or len(t) < 2:
            continue
        for suf in ("ing", "ed", "es", "s"):
            if len(t) > 4 and t.endswith(suf):
                t = t[: -len(suf)]
                break
        out.append(t)
    return out


def bm25(query: str, docs: list[str], k1: float = 1.4, b: float = 0.75) -> list[float]:
    q = tokenize(query)
    toks = [tokenize(d) for d in docs]
    if not docs or not q:
        return [0.0] * len(docs)
    avgdl = sum(len(t) for t in toks) / len(toks) or 1.0
    df = Counter()
    for t in toks:
        df.update(set(t))
    n = len(docs)
    scores = []
    for t in toks:
        tf = Counter(t)
        dl = len(t) or 1
        s = 0.0
        for term in q:
            if term not in tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            s += idf * tf[term] * (k1 + 1) / (tf[term] + k1 * (1 - b + b * dl / avgdl))
        scores.append(s)
    return scores


def search_knowledge(db: Session, query: str, kinds: list[str] | None = None, k: int = 5,
                     min_score: float = 0.5) -> list[dict]:
    q = db.query(KnowledgeItem)
    if kinds:
        q = q.filter(KnowledgeItem.kind.in_(kinds))
    items = q.all()
    scores = bm25(query, [f"{i.title} {i.title} {' '.join(i.tags or [])} {i.content}" for i in items])
    ranked = sorted(zip(items, scores), key=lambda x: x[1], reverse=True)
    out = []
    for item, score in ranked[:k]:
        if score < min_score:
            continue
        item.use_count = (item.use_count or 0) + 1
        entry = {
            "id": item.id, "kind": item.kind, "title": item.title, "status": item.status,
            "authority": {1: "informal", 2: "team", 3: "official/legal"}.get(item.authority, "team"),
            "effective_date": item.effective_date, "source": item.source,
            "score": round(score, 2), "content": item.content[:1500],
        }
        if item.status != "active":
            entry["warning"] = (f"This item is {item.status.upper()}"
                                + (f"; superseded by KB#{item.superseded_by_id}" if item.superseded_by_id else "")
                                + ". Do not rely on it without confirming.")
        out.append(entry)
    _flag_conflicts(out)
    return out


def _flag_conflicts(results: list[dict]) -> None:
    """Mark results that share a topic but differ in status, so the agent sees the contradiction."""
    by_title_tokens = {}
    for r in results:
        key = frozenset(tokenize(r["title"])[:4])
        by_title_tokens.setdefault(key, []).append(r)
    for group in by_title_tokens.values():
        statuses = {g["status"] for g in group}
        if len(group) > 1 and len(statuses) > 1:
            for g in group:
                g["possible_conflict_with"] = [x["id"] for x in group if x["id"] != g["id"]]


def find_similar_cases(db: Session, query: str, exclude_case_id: int | None = None, k: int = 5,
                       min_score: float = 1.0) -> list[dict]:
    cases = db.query(Case).filter(Case.id != (exclude_case_id or -1)).all()
    docs = [f"{c.title} {c.title} {c.summary} {c.category or ''} {c.resolution}" for c in cases]
    scores = bm25(query, docs)
    ranked = sorted(zip(cases, scores), key=lambda x: x[1], reverse=True)
    return [
        {"case_id": c.id, "title": c.title, "status": c.status, "category": c.category,
         "summary": (c.summary or "")[:400], "resolution": (c.resolution or "")[:400],
         "created_at": c.created_at.isoformat(timespec="minutes"), "score": round(s, 2)}
        for c, s in ranked[:k] if s >= min_score
    ]


def relevant_lessons(db: Session, query: str, k: int = 3) -> list[dict]:
    return search_knowledge(db, query, kinds=["lesson"], k=k, min_score=0.8)
