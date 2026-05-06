"""Check required placeholder coverage for complaint templates."""

from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import select

from src.processors.template_placeholders import (
    ensure_template_has_required_placeholders,
    missing_required_placeholders,
)
from src.storage.database import async_session_factory
from src.storage.models import ComplaintTemplate


async def run(*, apply: bool) -> int:
    async with async_session_factory() as session:
        result = await session.execute(select(ComplaintTemplate).order_by(ComplaintTemplate.id))
        templates = result.scalars().all()

        missing_count = 0
        changed_count = 0

        for template in templates:
            missing = missing_required_placeholders(template)
            if missing:
                missing_count += 1
                print(
                    f"[MISSING] id={template.id} type={template.recipient_type} "
                    f"name={template.name} -> {', '.join(missing)}"
                )

            if apply:
                changed, _ = ensure_template_has_required_placeholders(template)
                if changed:
                    session.add(template)
                    changed_count += 1

        if apply and changed_count:
            await session.commit()

        print(
            f"Checked={len(templates)} Missing={missing_count} "
            f"Changed={changed_count} Apply={apply}"
        )

    return 1 if missing_count and not apply else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Template placeholder coverage checker")
    parser.add_argument("--apply", action="store_true", help="Auto-fix missing placeholders")
    args = parser.parse_args()

    raise SystemExit(asyncio.run(run(apply=args.apply)))


if __name__ == "__main__":
    main()
