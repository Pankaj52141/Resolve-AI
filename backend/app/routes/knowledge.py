from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import get_current_user, require
from ..db import get_db
from ..knowledge import search_knowledge
from ..models import KnowledgeItem, User
from ..services import audit

router = APIRouter(prefix="/api", tags=["knowledge"])


class CreateKBReq(BaseModel):
    kind: str
    title: str
    content: str
    tags: list[str] = []
    source: str = ""
    authority: int = 2
    effective_date: str = ""


class UpdateKBReq(BaseModel):
    title: str | None = None
    content: str | None = None
    status: str | None = None
    authority: int | None = None
    superseded_by_id: int | None = None
    tags: list[str] | None = None


def _kb_dict(i: KnowledgeItem) -> dict:
    return {
        "id": i.id,
        "kind": i.kind,
        "title": i.title,
        "content": i.content,
        "tags": i.tags or [],
        "source": i.source,
        "authority": i.authority,
        "status": i.status,
        "superseded_by_id": i.superseded_by_id,
        "effective_date": i.effective_date,
        "case_id": i.case_id,
        "created_by": i.created_by,
        "use_count": i.use_count,
        "created_at": i.created_at.isoformat(),
    }


@router.get("/knowledge")
def list_knowledge(
    q: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if q and q.strip():
        kinds = [kind] if kind else None
        hits = search_knowledge(db, q.strip(), kinds=kinds, k=25, min_score=0.1)
        if status:
            hits = [h for h in hits if h["status"] == status]
        return {"items": hits, "search": True}
    query = db.query(KnowledgeItem)
    if kind:
        query = query.filter(KnowledgeItem.kind == kind)
    if status:
        query = query.filter(KnowledgeItem.status == status)
    items = query.order_by(KnowledgeItem.authority.desc(), KnowledgeItem.id.desc()).all()
    return {"items": [_kb_dict(i) for i in items], "search": False}


@router.post("/knowledge")
def create_knowledge(
    body: CreateKBReq,
    user: User = Depends(require("kb:manage")),
    db: Session = Depends(get_db),
):
    item = KnowledgeItem(
        kind=body.kind,
        title=body.title.strip(),
        content=body.content.strip(),
        tags=body.tags,
        source=body.source.strip() or f"Added by {user.name}",
        authority=max(1, min(3, body.authority)),
        effective_date=body.effective_date,
        created_by=user.name,
    )
    db.add(item)
    db.flush()
    audit(db, "kb_created", actor_type="user", actor=user.name, details={"kb_id": item.id, "title": item.title})
    db.commit()
    return {"item": _kb_dict(item)}


@router.patch("/knowledge/{kb_id}")
def update_knowledge(
    kb_id: int,
    body: UpdateKBReq,
    user: User = Depends(require("kb:manage")),
    db: Session = Depends(get_db),
):
    item = db.get(KnowledgeItem, kb_id)
    if not item:
        raise HTTPException(404, "Knowledge item not found")
    for field in ("title", "content", "status", "authority", "superseded_by_id", "tags"):
        val = getattr(body, field)
        if val is not None:
            setattr(item, field, val)
    audit(db, "kb_updated", actor_type="user", actor=user.name, details={"kb_id": item.id, "status": item.status})
    db.commit()
    return {"item": _kb_dict(item)}


@router.delete("/knowledge/{kb_id}")
def delete_knowledge(
    kb_id: int,
    user: User = Depends(require("kb:manage")),
    db: Session = Depends(get_db),
):
    item = db.get(KnowledgeItem, kb_id)
    if not item:
        raise HTTPException(404, "Knowledge item not found")
    db.delete(item)
    audit(db, "kb_deleted", actor_type="user", actor=user.name, details={"kb_id": kb_id})
    db.commit()
    return {"ok": True}
