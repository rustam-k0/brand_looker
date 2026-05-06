"""Complaints API Router."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from typing import List, Optional
import httpx
from datetime import UTC, datetime
from pydantic import BaseModel

from src.storage.database import get_session
from src.processors.complaint_generator import ComplaintGenerator
from src.storage.models import Complaint, ComplaintTemplate, Finding
from src.config import settings

router = APIRouter(prefix="/api/complaints", tags=["complaints"])


class DraftRequest(BaseModel):
    finding_ids: List[int]
    case_id: Optional[int] = None
    template_id: Optional[int] = None
    # Support for user-edited content during initial save
    recipient_email: Optional[str] = None
    customized_subject: Optional[str] = None
    customized_email_body: Optional[str] = None
    customized_claim_text: Optional[str] = None


class UpdateComplaintRequest(BaseModel):
    recipient_email: Optional[str] = None
    customized_subject: Optional[str] = None
    customized_email_body: Optional[str] = None
    customized_claim_text: Optional[str] = None
    status: Optional[str] = None


class DraftResponse(BaseModel):
    id: int
    status: str
    escalation_level: str
    recipient_email: Optional[str]
    customized_subject: Optional[str]
    customized_email_body: Optional[str]
    customized_claim_text: Optional[str]
    template_id: Optional[int] = None
    template_name: Optional[str] = None
    finding_ids: List[int] = []
    created_at: Optional[str] = None
    sent_at: Optional[str] = None

    class Config:
        from_attributes = True


@router.post("/preview", response_model=DraftResponse)
async def preview_complaint(request: DraftRequest, db: AsyncSession = Depends(get_session)):
    """Generate a complaint preview without saving to the database."""
    generator = ComplaintGenerator(db)
    try:
        complaint, template = await generator.generate_content(
            request.finding_ids, request.case_id, request.template_id
        )
        # Create a mock ID for serialization (not actually saved)
        complaint.id = 0 
        
        # Attach template name for UI
        if template:
            complaint._template_name = template.name
        else:
            complaint._template_name = None
            
        return _serialize_complaint(complaint)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _serialize_complaint(complaint: Complaint) -> dict:
    template_name = None
    if hasattr(complaint, '_template_name'):
        template_name = complaint._template_name

    return {
        "id": complaint.id,
        "status": complaint.status,
        "escalation_level": complaint.escalation_level or "none",
        "recipient_email": complaint.recipient_email,
        "customized_subject": complaint.customized_subject,
        "customized_email_body": complaint.customized_email_body,
        "customized_claim_text": complaint.customized_claim_text,
        "template_id": complaint.template_id,
        "template_name": template_name,
        "finding_ids": [f.id for f in (complaint.findings or [])],
        "created_at": complaint.created_at.isoformat() if complaint.created_at else None,
        "sent_at": complaint.sent_at.isoformat() if complaint.sent_at else None,
    }


@router.post("/draft", response_model=DraftResponse)
async def create_complaint_draft(request: DraftRequest, db: AsyncSession = Depends(get_session)):
    """Create a persistent complaint draft. Uses provided content or generates it."""
    generator = ComplaintGenerator(db)
    try:
        complaint, template = await generator.generate_content(
            request.finding_ids, request.case_id, request.template_id
        )
        
        # Override generated content if user provided their own
        if request.recipient_email is not None:
            complaint.recipient_email = request.recipient_email
        if request.customized_subject is not None:
            complaint.customized_subject = request.customized_subject
        if request.customized_email_body is not None:
            complaint.customized_email_body = request.customized_email_body
        if request.customized_claim_text is not None:
            complaint.customized_claim_text = request.customized_claim_text
            
        # Set status to DRAFT (since user is explicitly saving it now)
        from src.storage.models import ComplaintStatus
        complaint.status = ComplaintStatus.DRAFT.value

        db.add(complaint)
        await db.commit()
        await db.refresh(complaint)
        
        # Load findings for serialization
        result = await db.execute(
            select(Complaint)
            .where(Complaint.id == complaint.id)
            .options(selectinload(Complaint.findings))
        )
        loaded = result.scalar_one()
        
        # Attach template name
        if template:
            loaded._template_name = template.name
        else:
            # Try to find template by ID if it was passed
            if request.template_id:
                t = await db.get(ComplaintTemplate, request.template_id)
                loaded._template_name = t.name if t else None
            else:
                loaded._template_name = None
                
        return _serialize_complaint(loaded)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("", response_model=List[DraftResponse])
async def list_complaints(
    finding_id: Optional[int] = Query(None, description="Filter by finding ID"),
    status: Optional[str] = Query(None, description="Filter by status"),
    db: AsyncSession = Depends(get_session),
):
    """List complaints, optionally filtered by finding or status."""
    query = (
        select(Complaint)
        .options(selectinload(Complaint.findings))
        .order_by(Complaint.created_at.desc())
    )
    if status:
        query = query.where(Complaint.status == status)

    result = await db.execute(query)
    complaints = result.scalars().all()

    if finding_id is not None:
        complaints = [c for c in complaints if any(f.id == finding_id for f in c.findings)]

    # Attach template names
    serialized = []
    for c in complaints:
        c._template_name = None
        if c.template_id:
            t = await db.get(ComplaintTemplate, c.template_id)
            c._template_name = t.name if t else None
        serialized.append(_serialize_complaint(c))
    return serialized


@router.get("/{complaint_id}", response_model=DraftResponse)
async def get_complaint(complaint_id: int, db: AsyncSession = Depends(get_session)):
    """Get complaint details."""
    result = await db.execute(
        select(Complaint)
        .where(Complaint.id == complaint_id)
        .options(selectinload(Complaint.findings))
    )
    complaint = result.scalar_one_or_none()
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    complaint._template_name = None
    if complaint.template_id:
        t = await db.get(ComplaintTemplate, complaint.template_id)
        complaint._template_name = t.name if t else None
    return _serialize_complaint(complaint)


@router.patch("/{complaint_id}", response_model=DraftResponse)
async def update_complaint(complaint_id: int, request: UpdateComplaintRequest, db: AsyncSession = Depends(get_session)):
    """Update complaint draft details."""
    result = await db.execute(
        select(Complaint)
        .where(Complaint.id == complaint_id)
        .options(selectinload(Complaint.findings))
    )
    complaint = result.scalar_one_or_none()
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")

    update_data = request.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(complaint, key, value)

    db.add(complaint)
    await db.commit()
    await db.refresh(complaint)
    # reload with findings
    reloaded = await db.execute(
        select(Complaint)
        .where(Complaint.id == complaint_id)
        .options(selectinload(Complaint.findings))
    )
    loaded = reloaded.scalar_one()
    loaded._template_name = None
    if loaded.template_id:
        t = await db.get(ComplaintTemplate, loaded.template_id)
        loaded._template_name = t.name if t else None
    return _serialize_complaint(loaded)


@router.post("/{complaint_id}/send")
async def send_complaint(complaint_id: int, db: AsyncSession = Depends(get_session)):
    """Send the complaint email using Resend API."""
    result = await db.execute(select(Complaint).filter(Complaint.id == complaint_id))
    complaint = result.scalar_one_or_none()
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")

    if not complaint.recipient_email:
        raise HTTPException(status_code=400, detail="Recipient email is required to send")

    # Call Resend API
    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {settings.resend_api_key}",
                "Content-Type": "application/json"
            },
            json={
                "from": "Brand Looker <onboarding@resend.dev>",
                "to": [complaint.recipient_email],
                "subject": complaint.customized_subject or "Notice of Trademark Infringement",
                "html": complaint.customized_email_body or "",
                "attachments": [
                    {
                        "filename": "claim.txt",
                        "content": complaint.customized_claim_text or ""
                    }
                ] if complaint.customized_claim_text else []
            }
        )

        if response.status_code >= 400:
            raise HTTPException(status_code=response.status_code, detail=f"Failed to send email: {response.text}")

    complaint.status = "sent"
    complaint.sent_at = datetime.now(UTC).replace(tzinfo=None)
    db.add(complaint)
    await db.commit()
    return {"message": "Complaint sent successfully"}

@router.delete("/{complaint_id}")
async def delete_complaint(complaint_id: int, db: AsyncSession = Depends(get_session)):
    """Delete a complaint draft."""
    result = await db.execute(select(Complaint).where(Complaint.id == complaint_id))
    complaint = result.scalar_one_or_none()
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    
    await db.delete(complaint)
    await db.commit()
    return {"message": "Complaint deleted successfully"}
