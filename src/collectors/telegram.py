"""Telegram collector for direct search of channels, groups and bots."""

import asyncio
from typing import Any

from telethon import TelegramClient, functions, types
from telethon.sessions import StringSession

from src.config import settings
from src.storage.models import SourceType

from .base import BaseCollector, CollectorResult


class TelegramCollector(BaseCollector):
    """Search Telegram for brand-related content directly via MTProto API."""

    source_type = SourceType.TELEGRAM

    async def collect(self) -> list[CollectorResult]:
        """Search Telegram for brand-related content."""
        if not settings.telegram_api_id or not settings.telegram_api_hash:
            print("Telegram API credentials not configured, skipping Telegram collector")
            return []

        results: list[CollectorResult] = []
        
        # We use a session name that will create a .session file in the data directory
        session_path = str(settings.data_dir / settings.telegram_session_name)
        
        client = TelegramClient(
            session_path,
            int(settings.telegram_api_id),
            settings.telegram_api_hash,
        )

        try:
            await client.start()
            
            # If not authorized, we can't really do interactive login here easily
            # But the user should have authorized once.
            if not await client.is_user_authorized():
                print("Telegram client is not authorized. Please run the authorization script.")
                return []

            for keyword in self.keywords:
                try:
                    # Global search for channels and groups
                    search_result = await client(functions.contacts.SearchRequest(
                        q=keyword,
                        limit=50
                    ))
                    
                    # Process users (includes bots)
                    for user in search_result.users:
                        if isinstance(user, types.User):
                            if user.bot:
                                results.append(self._process_entity(user, keyword, "bot"))
                    
                    # Process chats (includes channels and groups)
                    for chat in search_result.chats:
                        if isinstance(chat, types.Channel):
                            entity_type = "channel" if chat.broadcast else "group"
                            results.append(self._process_entity(chat, keyword, entity_type))
                            
                except Exception as e:
                    print(f"Error searching Telegram for '{keyword}': {e}")
                
                # Small sleep to avoid flood limits
                await asyncio.sleep(1)

        finally:
            await client.disconnect()

        return results

    def _process_entity(self, entity: Any, keyword: str, entity_type: str) -> CollectorResult:
        """Process a Telegram user or channel entity into a CollectorResult."""
        
        username = getattr(entity, 'username', None)
        title = getattr(entity, 'title', None) or getattr(entity, 'first_name', "Unknown")
        
        if hasattr(entity, 'last_name') and entity.last_name:
            title = f"{title} {entity.last_name}"
            
        url = f"https://t.me/{username}" if username else None
        
        description = getattr(entity, 'about', "")
        if not description and hasattr(entity, 'username'):
            description = f"Telegram {entity_type}: @{username}"

        threat_level = self._assess_threat_level(title, description, url, entity_type)

        return CollectorResult(
            domain="t.me",
            url=url,
            source_id=str(entity.id),
            title=f"Telegram {entity_type.capitalize()}: {title}",
            description=description,
            threat_level=threat_level,
            matched_keyword=keyword,
            raw_data={
                "id": entity.id,
                "type": entity_type,
                "username": username,
                "verified": getattr(entity, 'verified', False),
                "restricted": getattr(entity, 'restricted', False),
                "scam": getattr(entity, 'scam', False),
                "fake": getattr(entity, 'fake', False),
            },
        )

    def _assess_threat_level(self, title: str, description: str, url: str | None, entity_type: str) -> str:
        """Specific threat assessment for Telegram entities."""
        text = f"{title} {description} {url or ''}".lower()
        
        # Scam/Fake flags from Telegram itself
        # (Note: raw_data has these, but we can also use them here if we passed the entity)
        
        if "bot" in entity_type:
            # Check for high-risk bot keywords
            if any(term in text for term in ["crack", "free", "premium", "vpn"]):
                return "high"
            return "medium"
            
        if any(term in text for term in ["crack", "keygen", "mod apk", "hack"]):
            return "high"
            
        if "official" in text or "support" in text:
            # Impersonation of support is high risk
            return "high"

        return self.determine_threat_level(title=title, description=description)
