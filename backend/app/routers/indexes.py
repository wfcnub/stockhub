"""
Index management router - CRUD operations for market indexes
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models import Index, Ticker
from app.schemas.common import INT32_MAX, errors
from app.schemas.market import (
    IndexCreate,
    IndexDeleteResponse,
    IndexListResponse,
    IndexResponse,
    IndexUpdate,
)

router = APIRouter(prefix="/indexes", tags=["indexes"])


@router.get("", response_model=IndexListResponse)
def list_indexes(
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    db: Session = Depends(get_db),
):
    """
    List all indexes with optional filtering.

    Returns list of indexes with their details.
    """
    query = db.query(Index)

    if is_active is not None:
        query = query.filter(Index.is_active == is_active)

    indexes = query.order_by(Index.code).all()

    return {
        "total": len(indexes),
        "data": [
            {
                "id": idx.id,
                "code": idx.code,
                "name": idx.name,
                "yfinance_suffix": idx.yfinance_suffix or "",
                "ticker_count": idx.ticker_count,
                "is_active": idx.is_active,
                "last_synced_at": idx.last_synced_at.isoformat() if idx.last_synced_at else None,
                "created_at": idx.created_at.isoformat() if idx.created_at else None,
            }
            for idx in indexes
        ],
    }


@router.get("/{index_id}", response_model=IndexResponse, responses=errors(404))
def get_index(
    index_id: int = Path(..., ge=1, le=INT32_MAX),
    db: Session = Depends(get_db),
):
    """
    Get a single index by ID.

    Returns the index details.
    """
    index = db.query(Index).filter(Index.id == index_id).first()

    if not index:
        raise HTTPException(status_code=404, detail=f"Index with id {index_id} not found")

    return {
        "id": index.id,
        "code": index.code,
        "name": index.name,
        "yfinance_suffix": index.yfinance_suffix or "",
        "ticker_count": index.ticker_count,
        "is_active": index.is_active,
        "last_synced_at": index.last_synced_at.isoformat() if index.last_synced_at else None,
        "created_at": index.created_at.isoformat() if index.created_at else None,
    }


@router.post("", response_model=IndexResponse, responses=errors(400))
def create_index(index_data: IndexCreate, db: Session = Depends(get_db)):
    """
    Create a new market index.

    Returns the created index.
    """
    existing = db.query(Index).filter(Index.code == index_data.code.upper()).first()
    if existing:
        raise HTTPException(
            status_code=400, detail=f"Index with code '{index_data.code}' already exists"
        )

    index = Index(
        code=index_data.code.upper(),
        name=index_data.name,
        yfinance_suffix=index_data.yfinance_suffix or "",
        is_active=True,
    )
    db.add(index)
    db.commit()
    db.refresh(index)

    return {
        "id": index.id,
        "code": index.code,
        "name": index.name,
        "yfinance_suffix": index.yfinance_suffix or "",
        "ticker_count": index.ticker_count,
        "is_active": index.is_active,
        "last_synced_at": index.last_synced_at.isoformat() if index.last_synced_at else None,
        "created_at": index.created_at.isoformat() if index.created_at else None,
    }


@router.patch("/{index_id}", response_model=IndexResponse, responses=errors(400, 404))
def update_index(
    index_data: IndexUpdate,
    index_id: int = Path(..., ge=1, le=INT32_MAX),
    db: Session = Depends(get_db),
):
    """
    Update an existing index.

    Supports partial updates (only provided fields are updated).
    """
    index = db.query(Index).filter(Index.id == index_id).first()

    if not index:
        raise HTTPException(status_code=404, detail=f"Index with id {index_id} not found")

    # Update fields if provided
    if index_data.code is not None:
        # Check if new code already exists
        existing = (
            db.query(Index)
            .filter(Index.code == index_data.code.upper(), Index.id != index_id)
            .first()
        )
        if existing:
            raise HTTPException(
                status_code=400, detail=f"Index with code '{index_data.code}' already exists"
            )
        index.code = index_data.code.upper()
    if index_data.name is not None:
        index.name = index_data.name
    if index_data.is_active is not None:
        index.is_active = index_data.is_active
    if index_data.yfinance_suffix is not None:
        index.yfinance_suffix = index_data.yfinance_suffix

    db.commit()
    db.refresh(index)

    return {
        "id": index.id,
        "code": index.code,
        "name": index.name,
        "yfinance_suffix": index.yfinance_suffix or "",
        "ticker_count": index.ticker_count,
        "is_active": index.is_active,
        "last_synced_at": index.last_synced_at.isoformat() if index.last_synced_at else None,
        "created_at": index.created_at.isoformat() if index.created_at else None,
    }


@router.delete(
    "/{index_id}",
    response_model=IndexDeleteResponse,
    responses=errors(404),
    response_model_exclude_unset=True,
)
def delete_index(
    index_id: int = Path(..., ge=1, le=INT32_MAX),
    hard_delete: bool = Query(
        False, description="Permanently delete the index (also deletes all associated tickers)"
    ),
    db: Session = Depends(get_db),
):
    """
    Delete an index.

    By default, performs a soft delete (sets is_active=False).
    Set hard_delete=true to permanently remove the index.

    Note: Hard delete will cascade delete all associated tickers and their data.
    """
    index = db.query(Index).filter(Index.id == index_id).first()

    if not index:
        raise HTTPException(status_code=404, detail=f"Index with id {index_id} not found")

    # Count associated tickers
    ticker_count = db.query(Ticker).filter(Ticker.index_id == index_id).count()

    if hard_delete:
        # Permanent delete - cascade will handle tickers
        db.delete(index)
        db.commit()
        return {
            "deleted": True,
            "hard_delete": True,
            "id": index_id,
            "code": index.code,
            "message": (
                f"Index '{index.code}' permanently deleted along with "
                f"{ticker_count} associated tickers"
            ),
        }
    else:
        # Soft delete
        index.is_active = False
        db.commit()
        return {
            "deleted": True,
            "hard_delete": False,
            "id": index_id,
            "code": index.code,
            "is_active": False,
            "message": (
                f"Index '{index.code}' deactivated (soft delete). "
                "Use hard_delete=true to permanently remove."
            ),
        }
