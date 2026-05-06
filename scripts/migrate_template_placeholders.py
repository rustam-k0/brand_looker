"""Mass-migrate existing templates to include required placeholders."""

from __future__ import annotations

import asyncio

from sqlalchemy import select

from src.processors.template_placeholders import ensure_template_has_required_placeholders
from src.storage.database import async_session_factory
from src.storage.models import ComplaintTemplate


async def run() -> None:
    async with async_session_factory() as session:
        result = await session.execute(select(ComplaintTemplate).order_by(ComplaintTemplate.id))
        templates = result.scalars().all()

        changed = 0
        for template in templates:
            updated, added = ensure_template_has_required_placeholders(template)
            if not updated:
                continue
            session.add(template)
            changed += 1
            print(
                f"[UPDATED] id={template.id} type={template.recipient_type} "
                f"name={template.name} added={', '.join(added)}"
            )

        await session.commit()
        print(f"Migration complete. total={len(templates)} changed={changed}")


if __name__ == "__main__":
    asyncio.run(run())
