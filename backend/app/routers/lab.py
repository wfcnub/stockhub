"""Strategy lab (#153): audit a combination of stored detector signals as a portfolio.

Read-only: ``POST`` only because the strategy is a JSON body; nothing is stored.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.lab.service import LabError, LabNotFoundError, run_audit
from app.schemas.common import errors
from app.schemas.lab import LabAuditRequest, LabAuditResponse

router = APIRouter(prefix="/lab", tags=["lab"])


@router.post("/audit", response_model=LabAuditResponse, responses=errors(400, 404))
def lab_audit(req: LabAuditRequest, db: Session = Depends(get_db)) -> Any:
    """Historical audit of stored signals matching any of the rules, as one portfolio."""
    try:
        return run_audit(db, req)
    except LabNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LabError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
