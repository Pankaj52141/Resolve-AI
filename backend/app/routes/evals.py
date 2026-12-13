from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import get_current_user, require
from ..db import get_db
from ..models import EvalRun, User
from ..services import audit

router = APIRouter(prefix="/api", tags=["evals"])

CASES_PATH = Path(__file__).resolve().parent.parent.parent / "evals" / "cases.json"


class RunEvalReq(BaseModel):
    mode: str = "deterministic"  # deterministic | live
    label: str = ""


@router.get("/evals/cases")
def list_eval_cases(user: User = Depends(get_current_user)):
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    return {"cases": cases}


@router.get("/evals/runs")
def list_eval_runs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    runs = db.query(EvalRun).order_by(EvalRun.id.desc()).limit(20).all()
    return {
        "runs": [
            {
                "id": r.id,
                "label": r.label,
                "model": r.model,
                "summary": r.summary,
                "results": r.results,
                "created_at": r.created_at.isoformat(),
            }
            for r in runs
        ]
    }


@router.post("/evals/run")
def run_eval_suite(
    body: RunEvalReq,
    user: User = Depends(require("eval:run")),
    db: Session = Depends(get_db),
):
    from evals.runner import run_suite

    report = run_suite(mode=body.mode)
    row = EvalRun(
        label=body.label or f"{body.mode} eval run",
        model=report["model"],
        summary=report["summary"],
        results=report["results"],
    )
    db.add(row)
    db.flush()
    audit(db, "eval_run_completed", actor_type="user", actor=user.name, details=report["summary"])
    db.commit()
    return {
        "run": {
            "id": row.id,
            "label": row.label,
            "model": row.model,
            "summary": row.summary,
            "results": row.results,
            "created_at": row.created_at.isoformat(),
        }
    }
