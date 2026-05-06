"""Legal Entities API Router."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime

from src.storage.database import get_session
from src.storage.models import LegalEntity

router = APIRouter(prefix="/api/legal-entities", tags=["legal-entities"])

class LegalEntityResponse(BaseModel):
    id: int
    name: str
    entity_type: str
    email: Optional[str] = None
    abuse_form_url: Optional[str] = None
    comment: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

@router.get("", response_model=List[LegalEntityResponse])
async def list_legal_entities(
    entity_type: Optional[str] = Query(None, description="Filter by entity type"),
    db: AsyncSession = Depends(get_session),
):
    """List all legal entities, optionally filtered by type."""
    query = select(LegalEntity).order_by(LegalEntity.name)
    if entity_type:
        query = query.where(LegalEntity.entity_type == entity_type)
    result = await db.execute(query)
    entities = result.scalars().all()
    return entities
