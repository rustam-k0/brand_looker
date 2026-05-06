"""Manager for Legal Entities."""

import json
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Optional

from src.storage.models import LegalEntity, LegalEntityType, TargetMetadataVersion


class LegalEntityManager:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def extract_and_store_from_metadata(self, metadata: TargetMetadataVersion):
        """Extract contacts from metadata and store them in LegalEntity."""
        
        # Extract registrar
        if metadata.domain_registrar and metadata.registrar_contacts:
            await self._ensure_entity_exists(
                name=metadata.domain_registrar,
                entity_type=LegalEntityType.REGISTRAR.value,
                contacts_json=metadata.registrar_contacts
            )
            
        # Extract hoster
        if metadata.hosting_provider and metadata.hosting_contacts:
            await self._ensure_entity_exists(
                name=metadata.hosting_provider,
                entity_type=LegalEntityType.HOSTING.value,
                contacts_json=metadata.hosting_contacts
            )

    async def _ensure_entity_exists(self, name: str, entity_type: str, contacts_json: str):
        """Check if entity exists, if not, create it and parse first email."""
        stmt = select(LegalEntity).where(
            LegalEntity.name == name,
            LegalEntity.entity_type == entity_type
        )
        existing_result = await self.db.execute(stmt)
        existing = existing_result.scalar_one_or_none()
        
        if not existing:
            # Try to parse email from contacts_json
            email = self._parse_first_email(contacts_json)
            
            new_entity = LegalEntity(
                name=name,
                entity_type=entity_type,
                email=email,
                comment="Auto-extracted from metadata"
            )
            self.db.add(new_entity)
            await self.db.commit()

    def _parse_first_email(self, contacts_json: str) -> Optional[str]:
        try:
            contacts = json.loads(contacts_json)
            if isinstance(contacts, list):
                for c in contacts:
                    if isinstance(c, dict) and 'email' in c:
                        return c['email']
                    if isinstance(c, str) and '@' in c:
                        return c
            elif isinstance(contacts, dict) and 'email' in contacts:
                return contacts['email']
        except Exception:
            pass
        return None

    async def find_entity_by_name(self, name: str, entity_type: str) -> Optional[LegalEntity]:
        """Find legal entity by name and type."""
        stmt = select(LegalEntity).where(
            LegalEntity.name == name,
            LegalEntity.entity_type == entity_type
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
