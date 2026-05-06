"""Complaint Templates API Router."""

import json
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Optional
from pydantic import BaseModel

from src.storage.database import get_session
from src.storage.models import ComplaintTemplate, RecipientType
from src.processors.template_placeholders import (
    ensure_template_has_required_placeholders,
    parse_template_variables_schema,
    placeholder_schema_for_recipient,
)

router = APIRouter(prefix="/api/templates", tags=["templates"])

# Mapping source → most likely recipient type (used for smart defaults)
SOURCE_TO_RECIPIENT_TYPE: dict[str, str] = {
    "certificate_transparency": RecipientType.REGISTRAR.value,
    "domain_typosquatting": RecipientType.REGISTRAR.value,
    "google_search": RecipientType.HOSTING.value,
    "brave_search": RecipientType.HOSTING.value,
    "urlscan": RecipientType.HOSTING.value,
    "github": RecipientType.PLATFORM.value,
    "google_play": RecipientType.PLATFORM.value,
    "app_store": RecipientType.PLATFORM.value,
    "telegram": RecipientType.PLATFORM.value,
    "manual": RecipientType.HOSTING.value,
}


class TemplateCreate(BaseModel):
    name: str
    description: Optional[str] = None
    recipient_type: Optional[str] = RecipientType.CUSTOM.value
    subject_template: Optional[str] = None
    body_template: Optional[str] = None
    claim_template: Optional[str] = None
    cta_template: Optional[str] = None
    variables_schema: Optional[str] = None  # JSON string


class TemplateUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    recipient_type: Optional[str] = None
    subject_template: Optional[str] = None
    body_template: Optional[str] = None
    claim_template: Optional[str] = None
    cta_template: Optional[str] = None
    variables_schema: Optional[str] = None


class TemplateResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    recipient_type: str = RecipientType.CUSTOM.value
    subject_template: Optional[str] = None
    body_template: Optional[str] = None
    claim_template: Optional[str] = None
    cta_template: Optional[str] = None
    variables_schema: Optional[dict] = None  # Parsed JSON for frontend

    class Config:
        from_attributes = True


def _serialize_template(t: ComplaintTemplate) -> dict:
    vars_schema = parse_template_variables_schema(t.variables_schema, t.recipient_type)

    return {
        "id": t.id,
        "name": t.name,
        "description": t.description,
        "recipient_type": t.recipient_type or RecipientType.CUSTOM.value,
        "subject_template": t.subject_template,
        "body_template": t.body_template,
        "claim_template": t.claim_template,
        "cta_template": t.cta_template,
        "variables_schema": vars_schema,
    }


@router.get("", response_model=List[TemplateResponse])
async def list_templates(
    recipient_type: Optional[str] = Query(None, description="Filter by recipient type"),
    db: AsyncSession = Depends(get_session),
):
    """List all complaint templates, optionally filtered by recipient_type."""
    query = select(ComplaintTemplate).order_by(ComplaintTemplate.recipient_type, ComplaintTemplate.name)
    if recipient_type:
        query = query.where(ComplaintTemplate.recipient_type == recipient_type)
    result = await db.execute(query)
    templates = result.scalars().all()
    return [_serialize_template(t) for t in templates]


@router.get("/suggest")
async def suggest_template(
    source: str = Query(..., description="Finding source (e.g. google_search)"),
    db: AsyncSession = Depends(get_session),
):
    """Return the best template suggestion for a given finding source."""
    suggested_type = SOURCE_TO_RECIPIENT_TYPE.get(source, RecipientType.HOSTING.value)
    result = await db.execute(
        select(ComplaintTemplate)
        .where(ComplaintTemplate.recipient_type == suggested_type)
        .order_by(ComplaintTemplate.name)
        .limit(1)
    )
    template = result.scalar_one_or_none()
    return {
        "suggested_recipient_type": suggested_type,
        "template": _serialize_template(template) if template else None,
    }


@router.post("", response_model=TemplateResponse)
async def create_template(request: TemplateCreate, db: AsyncSession = Depends(get_session)):
    """Create a new complaint template."""
    existing_result = await db.execute(select(ComplaintTemplate).where(ComplaintTemplate.name == request.name))
    if existing_result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Template with this name already exists")

    data = request.model_dump()
    # Serialize variables_schema back to JSON string if it came as dict
    if isinstance(data.get("variables_schema"), dict):
        data["variables_schema"] = json.dumps(data["variables_schema"])

    template = ComplaintTemplate(**data)
    if not template.variables_schema:
        template.variables_schema = json.dumps(placeholder_schema_for_recipient(template.recipient_type))
    db.add(template)
    await db.commit()
    await db.refresh(template)
    return _serialize_template(template)


@router.get("/{template_id}", response_model=TemplateResponse)
async def get_template(template_id: int, db: AsyncSession = Depends(get_session)):
    """Get a specific complaint template."""
    result = await db.execute(select(ComplaintTemplate).filter(ComplaintTemplate.id == template_id))
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return _serialize_template(template)


@router.put("/{template_id}", response_model=TemplateResponse)
async def update_template(template_id: int, request: TemplateUpdate, db: AsyncSession = Depends(get_session)):
    """Update a complaint template."""
    result = await db.execute(select(ComplaintTemplate).filter(ComplaintTemplate.id == template_id))
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    update_data = request.model_dump(exclude_unset=True)
    if isinstance(update_data.get("variables_schema"), dict):
        update_data["variables_schema"] = json.dumps(update_data["variables_schema"])
    for key, value in update_data.items():
        setattr(template, key, value)

    db.add(template)
    await db.commit()
    await db.refresh(template)
    return _serialize_template(template)


@router.post("/migrate-placeholders")
async def migrate_template_placeholders(
    apply: bool = Query(True, description="Apply migration changes"),
    db: AsyncSession = Depends(get_session),
):
    """Mass-migrate templates to include required recipient-specific placeholders."""
    result = await db.execute(select(ComplaintTemplate).order_by(ComplaintTemplate.id))
    templates = result.scalars().all()

    changed = 0
    details: list[dict[str, object]] = []

    for template in templates:
        updated, added = ensure_template_has_required_placeholders(template)
        if updated:
            changed += 1
            details.append(
                {
                    "id": template.id,
                    "name": template.name,
                    "recipient_type": template.recipient_type,
                    "added_placeholders": added,
                }
            )
            if apply:
                db.add(template)
        elif not template.variables_schema and apply:
            template.variables_schema = json.dumps(placeholder_schema_for_recipient(template.recipient_type))
            db.add(template)

    if apply:
        await db.commit()

    return {
        "status": "ok",
        "apply": apply,
        "total": len(templates),
        "changed": changed,
        "details": details,
    }


@router.delete("/{template_id}")
async def delete_template(template_id: int, db: AsyncSession = Depends(get_session)):
    """Delete a complaint template."""
    result = await db.execute(select(ComplaintTemplate).filter(ComplaintTemplate.id == template_id))
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    await db.delete(template)
    await db.commit()
    return {"message": "Template deleted"}
